# Ontology 六维反思报告 Spec（reflect-ontology-ai-first-dimensions）

## Why

用户给出 AI 本体论的六维框架（机器用规则体系：类/属性/限制三要素、刚性分类边界、自动推导隐式事实、拦截矛盾内容、与知识库骨架血肉、与 LLM 双向赋能），要求"从这些维度来反思下我们的ontology"。

本会话积累的实测证据（99 条失败分类、element_registry 120 条目统计、gate 22 条假阳性拒收、12 处 label 漂移 heal）证明：我们的 ontology 在该框架下存在**系统性、可量化的差距**。反思结论必须落进 UI（用户要求"ontology 的 ui 也要跟着改"），且全部改进项必须**框架优先、跨被测网站通用**（dealforce 只是验证实例）。

**战略定位**：ontology 是平台级资产——通过一个个项目的 case 生成与执行，持续**沉淀、积累并验证** ontology；最终反哺**业务**（结构化业务认知、权限矩阵、核心流程）与 **AI 使用**（为 LLM 提供刚性分类边界与抽取/生成约束）。本轮反思即该飞轮的一次校准：六维差距 = 资产质量的当前刻度，P0/P1 backlog = 下一圈飞轮的改进项。

**元验证原则（用户洞察）**：平台兼具**源代码分析**与 **case 执行**两类信源——本体应当比人工整理更准确。因此 test case 除验证被测系统外，SHALL 同步验证本体：执行证据（NOTFOUND→本体过期、heal 成功→本体修正、verify PASS→元素正确性信号、权限 verdict→权限层验证）回流为本体正确性信号。**沉淀正确的 ontology 是 case 的第二产出**。

### 核心实测证据表（六维对照）

| 用户框架维度 | 我们的现状（实测） | 差距 |
|---|---|---|
| 类（分类边界） | `element_type` 仅 4 个扁平值：button=56 / table_column=37 / form_field=21 / search_input=6；container 是字段不是类型，无层级 | 无刚性边界，靠 (page,label) 字面相似兜底 |
| 属性 | label/type/selector/container_anchor/field_name 等字段丰富 | 属性层健全 |
| 限制 | `preconditions` 字段**存在于 schema 但 0/120 填充**；`validators` 仅 10/120 且全部是 `required` 单规则 | 限制层是空壳——B 类 15 条失败（按钮 DISABLED 前置未满足）是这个洞的直接后果 |
| 刚性分类边界（形似不同类） | 身份退化到 (page,label)：label 大小写/拼写漂移 12 处（含活体拼写错误 "ppportunity"，铁证条目 ad78545d062a）；'Save Task' vs 'Save'、'Add Option' vs 'Add' 字面相似即误判 | 恰是"机器透过字面相似判断"的初级形态，没有刚性边界 |
| 自动推导隐式事实 | 无推导层：前置（等待按钮 enabled）不自动生成，intent hint 靠 LLM 文本推断 | 0/120 preconditions = 无从推导 |
| 拦截矛盾内容 | supervision gate 是唯一拦截器，但与生成器同源（共享同一 registry）→ 22 条 C 类假阳性拒收（root_cause 为空，'Quote Win/Loss Analyzer' 不在 registry 被误判为矛盾） | 没有第二信源，无法区分"真矛盾"与"同源错误" |
| 骨架与血肉 | element_registry（骨架）与 test_points/SOP（血肉）脱节：12 处 drift 靠 live census probe 事后 heal 回写 | 无事前同步机制 |
| 与 LLM 双向赋能 | 正向健全（LLM 生成降低搭建成本）；反向约束弱：冻结时间戳缺陷绕过本体校验（靠 P-Fix-FrozenTimestampVerify 事后补洞） | LLM 产出缺 ontology 硬校验回路 |

### ontology 资产完整清单（两层 + 消费回路）

我们的 ontology 不是一个文件，而是**两层资产 + 一组消费回路**（Health tab 报告 SHALL 完整罗列）：

**Layer 1 业务语义层**（per-project ontology，经 `api/ontology/load|save|infer` 读写，OntologyBrowser 呈现）：
1. 实体层级 EntityHierarchy（EntityDefinition：name/parent/id_field/label_field + 页面引用）
2. 三元组 Triples（subject-predicate-object，RelationType 受控）
3. 页面依赖 PageDependency
4. 核心流程 CoreFlow
5. 跨对象流程 CrossObjectFlow（步骤 + verdict）
6. 测试数据命名 TestDataNaming
7. 权限矩阵 Permission Matrix（RoleCapabilityCell / WritePermissionPage；FlowVerdict：denied_403|noop|unknown|allowed|n/a + PermissionEvidence）
8. 术语表 Glossary（terminology CRUD）
9. CQ Inventory 能力问题清单（harness-runtime-executability-precheck §15.3/15.4）

**Layer 2 元素级本体**（`notes/<project>/harness/`）：
10. element_registry.json（120 entries / 12 pages / 27 字段 schema）
11. test_points.json（测试点，label 关联）
12. live_ui_overrides/data/<project>.json（drift 活体回写）
13. census 产物（per-page 可见率/可靠性）

**消费回路**：生成器（scenario templates / case_generator_v2）、supervision gate、precheck、ontology-freshness-audit、census-reliability-audit、live-ui-drift-probe、执行器 verify_engine

**两层结构性发现（六维反思新增一节）**：限制与身份在两层之间**断裂**——
- Layer 1 有"类"（实体/三元组）也有"限制"（权限矩阵 + verdict），但 Layer 2 的元素**不引用实体**（registry 27 字段中无 entity/triple 归属字段）、`preconditions` 全空
- Layer 2 有属性有身份，但缺类归属与限制；Layer 1 有类与限制，但缺元素落地
- 结论：六维差距的根因之一是**两层本体未对齐**——P0-2 身份统一应顺带把元素挂接到实体（类归属），P0-1 限制层应衔接 Layer 1 的实体约束与权限证据（权限 verdict 已可推导"该角色可写此页"这类前置）

### 与既有 spec / skill 的真实关系

经检索 `.trae/specs`（180+ change-id）**不存在**"v2 消费闭环"spec 及 R0-R5 条目（v2 review 前提已证伪）。实际关联：

- **skill: ontology-freshness-audit**——已把 (page,label) 漂移做成生成门禁（阈值 10%）；P0-2 身份统一将改变其身份键（迁移路径见 backlog）
- **skill: live-ui-drift-probe**——live 探针回写（live_ui_overrides/data/<project>.json）；P1-4 第二信源的数据基础已存在
- **skill: census-reliability-audit**——per-page 可见率/可靠性审计；P0-1 限制层采集复用其 census 产物
- **spec: harness-runtime-executability-precheck**（§15.3/15.4，OntologyBrowser CQ Inventory tab 引用）——元素可执行性门禁与 P0-2 label 降级需协调迁移

## What Changes

1. **反思报告落进 UI**：
   - OntologyBrowser（`CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/OntologyBrowser/`）新增 **Ontology Health 本体健康 tab**：战略定位段（飞轮：项目 case 生成执行 → 沉淀验证 ontology → 服务业务与 AI）+ 六维反思正文（每维=现状机制/实证证据/差距结论）+ P0/P1 backlog 卡片；英文内容、中英对照标签、Fluent 风格、图文并茂（AntD Statistic/Progress/Table，沿用该页既有双语标题模式）
   - **证据数据分两类**（不新增 markdown 报告文件）：
     - *registry 统计类*（条目数/类型分布/preconditions 填充率/drift 数）→ **运行时从 Elements tab 同一数据源计算**——否则 P0-1 落地之日就是报告失真之时
     - *会话快照类*（99 条失败分类、canary 结果、铁证条目）→ 常量 + 显式 as-of 日期戳（"batch 9/17–9/18 snapshot"）
   - 新增 **Elements 元素 tab**：元素级 ontology 首次在 UI 呈现——按 element_type 分组的 registry 表（element_id、label、constraints 列、label_drift_history 时间线、census 可见率徽章）；数据源 `notes/<project>/harness/element_registry.json`，若无现成 API 则新增只读端点；constraints 空态文案与 backlog 闭环（见 Scenario）
2. **P0/P1 改进 backlog**（含规模估计、依赖、对 case/coverage 的影响预估；**只立项不实现**——每项后续独立 spec 推进）：

| # | 项 | 证据关联 | 预期收益 | 规模 | 依赖 | 对 case/coverage |
|---|---|---|---|---|---|---|
| P0-1 | 限制层结构化：census 采集 enabled_if/visible_when 填充 `preconditions`，生成器按其推导隐式等待 | B 类 15 条 | 直接消 B 类 | **中**（schema 字段与 census 框架已在） | 无 | case 数不变；B 类失败消除 |
| P0-2 | 身份统一：element_id 升为唯一主键，label 降级为 display 属性；**元素挂接实体（entity 归属字段，修复两层断裂的"类"缺失）**；迁移路径=registry-first 查找 + label-fallback；**含 ontology-freshness-audit 身份键迁移：过渡期并行双键（element_id 主 + (page,label) fallback），audit 双列输出，确认无回归后切换** | 12 处漂移 | 漂移不再引发身份漂移 | **大**（消费方广） | 无，排 P0-1 后启动 | case 数不变；A 类 drift 失败减少 |
| P1-3 | 推导层：从 constraints 自动生成隐式前置步骤 | 依赖 P0-1 产物 | 结构性补强 | **中** | **hard blocked by P0-1** | case 数不变，单 case 步骤数+（隐式前置） |
| P1-4 | 第二信源矛盾拦截：gate 增用 live census 作独立校验源 | C 类 22 条空 root_cause | 消同源假阳性 | **中**（live-ui-drift-probe 数据已在） | 无 | **+22 条找回被误拒 case → coverage ↑** |
| P1-5 | LLM 产出 ontology 硬校验：生成后过 schema 校验（label 必须命中 registry 或标记 new_element；selector 类型受控） | 冻结时间戳 9 条（事后补洞→事前拦截） | 把 P-Fix 类修复前移 | **小-中**（batch_standardizer 已有校验挂点） | 无 | 可能 −不合格 case（质量换数量） |
| **P0-3** | **本体验证回路 + 落库补全（元验证，用户洞察）**：① 执行证据回流——NOTFOUND→本体过期、heal→修正、verify PASS→元素正确性信号、权限 verdict→权限验证；② 落库三步：A) permission_matrix/live_ui_overrides 纳入 HarnessCanonicalFile 镜像（补缺口）→ C) 新增 OntologyVerificationEvidenceEntity（element_id/ontology_version/case_id/verdict）支撑证据回路 → B) 全量结构化关系表按需后置；③ **收敛判据**（六项目标阈值，Health tab 显示达标状态）与 **冲突裁决规则**（活体优先 / 双活体一致且属 baseline 内既有元素漂移 → 自动 heal 写回，超出 baseline → 人工裁决 / 单信源进人工仲裁队列 / heal 带历史可回滚）——详见 ADDED Requirement | 全部 99 条失败的元层意义；DB 无证据关联表 | 本体准确度可度量、可趋优且**有裁判**；"沉淀正确的 ontology"成为 case 第二产出 | **大**（①②各中） | 无硬前置；C 与 P0-2 的 element_id 主键天然协同 | 不改 case 数；本体准确度↑ → 生成质量↑ |

### 落库结构完整性结论（用户要求落库，实测 DB）

**现状**：ontology 落库采用**内容镜像模型**——`HarnessCanonicalFileEntity`（ProjectId + FileName + Content nvarchar(max) + Version + Source + Checksum，(ProjectId,FileName) 唯一索引），"DB 是真相、本地文件是缓存"。

- **已落库**（镜像）：ontology.yaml、element_registry.json、test_points.json、triples.json、operation_registry.json、entity_classification.json、ontology_rebuilt.json、ontology_gap_report.json、doc_rules.json 等（artifact_persister PERSIST_FILE_NAMES）
- **未落库**：permission_matrix JSON（permission_matrix/data/<project>.json）、live_ui_overrides JSON
- **结构化表（卫星件）**：TerminologyEntity、TermKnowledgeEntity、DomCensusSnapshotEntity、UiDriftReportEntity、ElementAliasDictionaryEntity、IntentEntity/IntentMappingEntity、CapabilityGapEntity/CapabilityLearnedEntity
- **完整性结论**：镜像覆盖尚可（缺权限矩阵与 drift overrides 两件），但**三个结构级缺口**：① 本体内容不可 SQL 查询/JOIN（OntologyBrowser 靠前端解析 yaml blob）；② **无本体↔案例执行证据关联表**——"case 验证本体"回路没有数据地基（P0-3-C 补）；③ Version 只有计数器，无历史 diff 能力。**落库建议顺序：A（补镜像，天级）→ C（证据表，元验证地基）→ B（全量结构化，按需）**

3. **框架级通用性要求**：六维反思与全部 backlog 项按**框架层**定义（schema/流水线/UI 组件），per-project 实例化沿用 `notes/<project>/harness/` + OntologyBrowser 项目选择器；dealforce 仅作验证实例。覆盖的战略增长来源 = 通用化让更多被测网站低成本接入
4. **差量 run 能力（用户要求，最小版防过度设计）**：本体进化不应每次全量重跑 harness pipeline——新增薄编排 `scripts/ops/delta_run.py`，**只封装两条已验证既有路径**：A) `rerun-affected`（change_impact_report.affected_case_ids → rerun_with_canary --canary 3 先行）；B) `regen-delta`（run_pipeline --from-stage generate + --import-mode incremental → 再走 A）。启动点落在 **OntologyBrowser Health tab 的 Delta Run 卡片**（两按钮：Rerun affected / Regenerate delta，dry-run 预估 → 确认执行 → 结果回链）。不做 scope 下拉、(page,label) 反查 fallback（v2，待 P0-2 身份统一后再议）

### 对 harness / case / coverage 的影响（回答"要重跑不"）

**本次改造（两个 UI tab + 报告 + 立项 + delta_run 编排脚本）不触碰生成/执行流水线内部：不需要重跑任何 harness，case 数与 code coverage 均不变。** delta_run 是**新增的能力与启动点**——本体进化后用户**可以**只跑受影响部分（而非必须全量），但本次 apply 阶段不自动执行任何重跑。backlog 落地后的逐项影响见上表最右列——唯一直接增加覆盖的是 P1-4（+22 条找回）；Health tab 中需明示此结论。

**明确不做（本次 apply 阶段）**：实现 P0/P1 任何后端流水线改动（constraints 采集、身份迁移、gate 改造、硬校验回路均属后续独立 spec）。**scope 边界裁定（回应 review）**：本次交付 = 反思报告 + 两个 UI tab + 收敛判据/裁决规则的**定义与展示** + delta_run 薄编排（Task 4/5，用户明确要求的能力，非 P0/P1 项）；P0-3 证据表/落库/裁决规则**实现**、(page,label) 反查 fallback 均属后续 spec——描述≠实现承诺，无自相矛盾

## Impact

- Affected specs: 无既有 spec 被修改；backlog 项为后续候选 spec（constraints-layer / element-identity-unification / gate-second-source / llm-output-hard-validation）
- Affected code:
  - `CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/OntologyBrowser/`（新增 2 个 tab 组件 + tab 注册 + Delta Run 卡片）
  - `CN_Digital_AITesting_MCPPlaywrightCMP/scripts/ops/delta_run.py`（新增：差量编排，复用 run_pipeline/case_importer/rerun_with_canary 既有接口）
  - 后端仅可能新增 2 个最小端点：只读 API（serve element_registry.json）+ POST /api/harness/delta-run（既有触发端点可复用则不加）
- 不触发任何 harness 重跑（delta_run 默认 dry-run，执行需用户确认）；case 数与 coverage 不变（P1-4 的 +22 属后续独立 spec 的预期收益）

## ADDED Requirements

### Requirement: Ontology Health tab（本体评估报告，随迭代再生）

OntologyBrowser SHALL 新增 **Ontology Health 本体评估报告 tab**——评估报告而非一次性文档，随每轮 case 生成/执行迭代再生；SHALL 复用既有健康卡组件模式（PermissionHealthCard / PermissionBadge）卡片化呈现：战略定位段（含元验证原则）+ 资产完整清单 + 六维正文（现状机制/实证证据/差距结论 × 6）+ backlog 卡片（规模/依赖/case 影响预估，含 P0-3 元验证与落库方案）+ 落库结构完整性结论卡 + 指标区（本体验证指标与双向赋能指标）。**趋势区 v1 边界**：本 spec 只做"当前值 + as-of 戳"展示，不实现历史对比——趋势历史化依赖 P0-3-C 证据表，落地后自动生效；本轮显示空态 "Trend history awaiting P0-3 evidence table"。registry 统计 SHALL 运行时计算，快照证据 SHALL 带 as-of 戳；每轮报告以 as-of 戳区分轮次。

#### Scenario: 双向赋能指标（本体 ↔ LLM，六维之"双向赋能"的量化）

- **WHEN** 用户查看 Health tab 的双向赋能指标区
- **THEN** 正向（LLM→本体，降低搭建成本）SHALL 呈现：
  - **推断采纳率 Inference acceptance rate**：ontology infer 产出被保留的比例（当前无 infer-vs-final diff 记录 → "Awaiting P0-3 evidence" 空态）
  - **元素自动发现占比 Auto-discovered share**：registry 经 census/推断自动采集 vs 人工补录的比例（registry 已有 `dom_source`/`source_file` 字段，运行时可算）
- **AND** 反向（本体→LLM，约束产出）SHALL 呈现：
  - **步骤 label 命中率 Label registry hit rate**：生成 case 的步骤 label 命中 registry 的比例（generated_cases × registry，现在可算；C 类 22 条 gate 拒收即未命中实证）
  - **幻觉元素率 Hallucinated element rate**：case 引用但 registry 不存在的元素比例（现在可算；'Quote Win/Loss Analyzer' 即实例）
  - **产出拦截率 Output interception rate**：P1-5 硬校验拦截的 LLM 产出缺陷比例（→ "Awaiting P1-5" 空态）
  - **冻结 token 缺陷逃逸数 Frozen-token escapes**：快照基线 9 条（P-Fix-FrozenTimestampVerify 后应为 0，重跑数据可验证）
- **AND** 每项指标 SHALL 带可算性徽章：`Computable now` / `Awaiting P0-3` / `Awaiting P1-5`，未算出基线数字前不得写死数值

#### Scenario: 本体验证指标（元验证可视化）

- **WHEN** 用户查看 Health tab
- **THEN** 可见本体验证指标区：元素验证覆盖率（被 ≥1 条已执行 case 覆盖的元素比例）、drift 事件数与 heal 成功率、权限 verdict 分布——这些指标的数据地基即 P0-3-C 的证据表（当前无表，指标卡显示 "Awaiting P0-3 evidence table" 空态并链接 backlog）

#### Scenario: 限制层维度的证据引用

- **WHEN** 报告陈述"限制层是空壳"
- **THEN** 必须引用实测数据：`preconditions` 0/120、`validators` 10/120 全为 required
- **AND** 关联 B 类 15 条失败（'Save Task' 11 + 'Create Deal & Proceed to Scoring' 4）

#### Scenario: 证据数据不漂移

- **WHEN** registry 数据变化（如 P0-1 落地后 preconditions 填充率上升）
- **THEN** Health tab 统计数字随数据源自动更新（运行时计算），仅快照类证据保持 as-of 静态

#### Scenario: 重跑影响明示

- **WHEN** 用户查看 Health tab
- **THEN** 可见"本次改造无需重跑 harness、case/coverage 不变；P1-4 落地后 +22 条"的影响说明

### Requirement: Elements tab（元素级 ontology UI 呈现）

OntologyBrowser SHALL 新增 Elements tab：按 element_type 分组的 registry 表，含 element_id、label、constraints、drift 历史、census 可见率；数据按项目实例化读取。

#### Scenario: constraints 空态与 backlog 闭环

- **WHEN** 元素行 constraints 为空
- **THEN** 空态文案为 "Constraints not yet collected — see Ontology Health → backlog P0-1"（限制尚未采集 — 见本体健康 tab 改进项 P0-1），把 UI 空态与改进项关联而非裸"暂无数据"

#### Scenario: 元素视图补齐

- **WHEN** 用户在任一项目打开 OntologyBrowser
- **THEN** 能看到元素级 registry（此前仅有业务实体/三元组/权限视图）

### Requirement: 迭代进化机制（evolution loop）

ontology SHALL 通过「生成 → 执行 → 证据回流 → 本体修正 → 更优生成」的闭环持续进化；评估报告 SHALL 每轮迭代再生一次，且差距结论随改进项落地而收敛（六维刻度逐轮趋优）。

#### Scenario: 一轮迭代后的评估再生

- **WHEN** 一轮 case 生成与执行完成（如 77 案失败池重跑、P0 项落地后的下一轮）
- **THEN** Health tab 重新计算运行时统计（drift 事件 / heal 成功率 / 元素验证覆盖），快照证据更新 as-of 戳
- **AND** 报告的差距结论随之收敛（如 P0-1 落地后"限制层空壳"降级为历史刻度，指标趋势区可见前后对比）

### Requirement: 收敛判据与证据冲突裁决（evaluation 有裁判、heal 有规则）

评估报告 SHALL 定义六项收敛阈值，Health tab 按指标显示达标状态徽章（on-track / off-track / awaiting-evidence）；未采集到基线的指标 SHALL 显示 awaiting-evidence 而非写死数值。

| # | 指标 | 目标阈值 | 当前基线 |
|---|---|---|---|
| C1 | 步骤 label 命中率 | ≥ 95% | 本 spec tasks.md **Task 1.7** 实施时计算实数（数据源已具备；C 类 22 条为实证下界） |
| C2 | 幻觉元素率 | < 2% | 本 spec tasks.md **Task 1.7** 实施时计算实数（'Quote Win/Loss Analyzer' 即实例） |
| C3 | preconditions 填充率 | ≥ 80% | 0/120 |
| C4 | 元素验证覆盖率 | ≥ 90% | awaiting P0-3-C |
| C5 | drift heal 成功率 | ≥ 95% | 12/12（单轮） |
| C6 | gate 假阳性拒收 | 0 条 | 22 条（C 类） |

本体证据冲突 SHALL 按以下规则裁决（**本 spec 只做定义与规则展示；实现属 P0-3 后续 spec**）。

**Baseline 守护（分级，用户裁定）**：baseline 内既有元素的漂移修正**可自动写回**——本体的一次发掘不必圆满，双活体一致的活体证据即真相；**超出 baseline 的变更**（新增/删除元素、结构性变化）**不自动写回**，是否跟随 drift 修订 baseline 由人工裁决：

1. **活体优先**：census/live probe 确认元素存在而执行报 NOTFOUND → 判定为执行侧问题（等待/selector），不改本体
2. **双活体一致 → baseline 内自动 heal**：live probe 与 census 两个独立活体信源一致确认 baseline 内既有元素 label 已变（label 级修正）→ 自动 heal 并写 label_drift_history（from/to/at，沿用现有机制）；新增/删除元素或结构性变更不适用本条
3. **单信源 → 人工仲裁队列**：仅有执行证据（无活体确认）或两活体结论矛盾 → 进仲裁待办（依赖 P0-3-C 证据表）；本 spec Health tab 仅留 Arbitration 占位空态（"Awaiting P0-3 evidence table"），不实现队列
4. **可回滚**：每次 heal 均带 label_drift_history + P0-3-C 证据关联（case_id/as-of），错误 heal 可按历史恢复

#### Scenario: 冲突裁决占位（本 spec 交付形态）

- **WHEN** 用户查看 Health tab 的收敛判据卡
- **THEN** 四条裁决规则以说明文本呈现；Arbitration 区显示空态 "Awaiting P0-3 evidence table" 并链接 backlog P0-3
- **AND** P0-3 落地后，该区按规则 1-4 接入真实证据流（届时 NOTFOUND+双活体否证 → 执行侧归因；活体矛盾 → 待裁决条目）

### Requirement: 差量 run（delta-run）与 OntologyBrowser 启动点

本体进化 SHALL 支持差量 run：本体局部变更后无需全量重跑 harness pipeline。SHALL 新增**薄编排** `scripts/ops/delta_run.py`，只封装两条已验证既有路径：**A) `rerun-affected`**（change_impact_report.affected_case_ids → rerun_with_canary `--canary 3` 先行）；**B) `regen-delta`**（run_pipeline `--from-stage generate` + `--import-mode incremental` → 再走 A）。SHALL 在 OntologyBrowser Health tab 提供 **Delta Run 卡片**作为启动点（两按钮，不做 scope 下拉）；SHALL 默认 dry-run，执行需用户显式确认；SHALL 不改动既有 pipeline 各阶段内部逻辑；(page,label) 反查 fallback 不在本次范围（待 P0-2 后再议）。

#### Scenario: heal 后差量再生成

- **WHEN** 用户在 Health tab Delta Run 卡片点击 Rerun affected（或 Regenerate delta）的 Dry Run
- **THEN** 显示差量预估：受影响 case 集（change_impact_report.affected_case_ids，带来源报告 as-of 戳）
- **WHEN** 用户确认执行
- **THEN** 走对应路径（A 直接 canary 重跑；B 先增量再生成+导入再 canary 重跑）
- **AND** 结果与 as-of 戳回写 Health tab 指标区，报告落 `notes/<project>/harness/_delta_run_report.json`

### Requirement: 框架级通用性 + 战略定位

反思报告与全部 backlog 项 SHALL 以框架层语言定义，per-project 仅作实例化与验证；报告 SHALL 以战略定位段明示飞轮意义（项目 case 生成执行 → 沉淀积累验证 ontology → 服务业务与 AI）。

### Requirement: backlog 可追溯

每个 backlog 项 SHALL 可追溯到具体实测数据与失败分类条数（P0-1→B 15；P0-2→12 处漂移+freshness audit 双键迁移路径；P1-3→hard blocked by P0-1；P1-4→C 22；P1-5→D 9），并标注规模估计与 case/coverage 影响。
