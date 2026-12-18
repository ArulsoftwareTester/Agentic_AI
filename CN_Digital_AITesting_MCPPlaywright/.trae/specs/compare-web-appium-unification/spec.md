# 以 Harness 17 个 Stage 为主线：Web 与 Appium 统一性比较分析 Spec

## Why

项目用例生产与执行的权威编排是 `scripts/semantic_harness/_90_pipeline/run_pipeline.py` 的 `STAGE_ORDER`（L1028-1046），**正好 17 个 stage**。该流水线目前深度耦合 Playwright/Web 语义（DOM census、selector、页面快照），移动端 Appium 栈是并行新建的。需要以这 17 个 stage 为分析单元，逐个比较 Web 端与 Appium 端的思路和方法，回答"能否完全统一"。

## 17 个 Stage 清单（来自 run_pipeline.py STAGE_ORDER）

| # | stage | 职责 | 平台耦合预判 |
|---|---|---|---|
| 1 | `source_probe` | 源码静态探针 + 导航菜单 + 元素注册表 + ontology | BE/FE 源码层面，待确认 |
| 2 | `entity_classification` | 4 层业务/技术实体拆分 | 待分析 |
| 3 | `stage_1_6_cq_quality_assurance` | CQ 生成 + R1-R8 + 质量报告 | 待分析 |
| 4 | `runtime_census` | Playwright DOM census → runtime_dom_inventory.json | **强耦合 Web**（Playwright DOM） |
| 5 | `semantic_builder` | intent_extractor + ast_rules + semantic_model | 待分析 |
| 6 | `semantic_finalize` | 质量门禁（快照定稿 + manifest） | 待分析 |
| 7 | `ontology_audit` | P2-A 新鲜度门禁（element_registry vs census 漂移检测） | 待分析 |
| 8 | `case_generator` | 用例生成 + DNA 握手 + search_discoverer | 待分析 |
| 9 | `scenario_coverage_check` | 扫描 8 类 LLM fallback 场景合成补缺用例 | 待分析 |
| 10 | `standardize` | LLM 生成 IntentHints（01-StandardizeTestSteps prompt） | 待分析 |
| 11 | `resolver` | 注入 resolved_url / resolved_menu_path（DNA 机制） | 待分析 |
| 12 | `whole_case_validation` | 静态逐用例预检（Categories A-D） | 待分析 |
| 13 | `validation` | dry_run_audit + convergence_audit + dry_run_engine | **待分析**（dry_run 真实打开浏览器） |
| 14 | `capabilitygap_processing` | CapabilityGap 表处理 + 模板自动扩展 | 待分析 |
| 15 | `precheck` | P1-Precheck 运行时可执行性预检 | **待分析**（真实浏览器） |
| 16 | `import_postprocess` | case_importer + executor_extender + pre_sediment | 待分析 |
| 17 | `auto_execute` | 可选：TestCaseEnqueueService 入队执行 | 待分析 |

## What Changes

- **新建** `docs/web-vs-appium-unification-analysis.md`：以上表 17 个 stage 为单元逐段分析
- **每个 stage 固定模板**：职责与产物 → Web 端实现（文件/方法）→ Appium 端现状（复用/适配/缺失）→ 三分类结论（**已统一** / **可统一**（附改造点）/ **不可统一**（物理边界 + Appium 替代物））
- **总体结论**：分层回答"完全统一"可行性——数据/模型层（哪些 stage 平台无关可直接复用）、探测/执行层（需平台适配层的 stage）、交互层（必须双轨的 stage）
- 不修改任何源代码

## Impact

### Affected specs
- `add-appium-driver` / `audit-appium-flow-gaps` / `add-fake-appium-server-tests`（Appium 现状为分析输入）
- 结论可能催生后续 delta spec（如"Appium 接入 runtime_census/precheck"）

### Affected code
- 仅新增 `docs/web-vs-appium-unification-analysis.md`
- 只读分析对象：`run_pipeline.py`（17 stage 编排）、`stage_contracts.py`、各 stage 模块、`src/appium_server/**`、`src/mcp_server/nl_tools_registry.py`

## ADDED Requirements

### Requirement: 17-Stage 逐段统一性分析

系统 SHALL 提供以 `STAGE_ORDER` 17 个 stage 为单元的对比文档，每个 stage 按固定模板分析并给三分类结论，结论附代码证据。

#### Scenario: 全覆盖
- **WHEN** 文档完成
- **THEN** 17 个 stage 每个都有独立分析段落，无遗漏

#### Scenario: 结论可执行
- **WHEN** 团队规划 Appium 接入流水线
- **THEN** "可统一"stage 附落地建议（改哪个编排文件/需要什么平台参数），"不可统一"stage 附 Appium 替代方案与双轨边界

#### Scenario: 反模式提示
- **WHEN** 给出统一建议
- **THEN** 附强行统一的风险（DOM 假设渗入共享模型、census 语义不适用 Native UI 等）
