# Tasks

## 阶段一：Harness 机制深度调研（只读）

- [ ] **Task 1**: 熟读 17-stage 流水线工作机制
  - [ ] SubTask 1.1: 精读 run_pipeline.py 各 stage 函数（Stage 0 prerun + STAGE_ORDER 17 项），理解调度顺序、跳过条件、增量模式（--from-stage / case-level stages）
  - [ ] SubTask 1.2: 逐 stage 记录：输入/输出 artifact、执行引擎（Playwright/LLM/SQL/文件）、平台假设定位（硬编码 Playwright/DOM/URL/selector 的文件与行号）
  - [ ] SubTask 1.3: 理解 IntentHints 全生命周期（standardize 生成 → resolver 精炼 → audit 校验 → import 落库 → 执行时 llm_fallback）与 lockedStepScript 机制
  - [ ] SubTask 1.4: 理解 dry_run_engine 与 precheck 的真实执行方式（如何打开浏览器、如何判定步骤通过/失败）
  - [ ] SubTask 1.5: 产出《17-stage 机制笔记 + Appium 差距清单》文档（docs/）

## 阶段二：适配设计（只读，产出设计）

- [ ] **Task 2**: 制定 Appium 适配设计
  - [ ] SubTask 2.1: 按差距清单逐项设计：每个缺口选 定（A 复用现有 Appium 能力 / B 新增小功能 / C 显式声明不支持并跳过），拒绝过度设计
  - [ ] SubTask 2.2: 设计 IntentHints/用例的 platform 标记与分流点（census、dry_run、precheck、import、execute 五处），确认与 IntentHintSchema.cs ↔ intent_models.py 同步约束的兼容方案
  - [ ] SubTask 2.3: 设计测试方案（fake_appium_server 复用面、SchemaSyncTests、Web 回归面）

## 阶段三：实施（改代码）

- [x] **Task 3**: census 平台分流（Appium page source census）
- [x] **Task 4**: standardize/resolver 对 App 用例的 IntentHint 生成适配（Appium locator 语义）
- [x] **Task 5**: validation/dry_run 按 platform 分流到 appium_executor（复用 12-action 链）
- [x] **Task 6**: precheck 的 Appium 分支（支持无设备 fake server 预检）
- [x] **Task 7**: import_postprocess 与 auto_execute 的 platform 标记与执行分流
- [x] **Task 8**: 文档同步（appium-test-flow-reference.md 增补 harness 接入章节）

## 阶段四：验收

- [x] **Task 9**: 全量回归与端到端验证
  - [x] SubTask 9.1: 既有 appium_server 测试全绿（36+ 新增）——36 passed
  - [x] SubTask 9.2: SchemaSyncTests 9 passed——9 passed / 16 skipped
  - [x] SubTask 9.3: Web 侧 run_pipeline 行为不变（Web 回归证据）——锚测试 268 passed（platform_step_leak/starturl/case_importer/pre_sediment/precheck_failed_only 224 + dna 44）；全仓 stash 基线对比：failed/error 集合与基线一致（343 failed + 38 errors 全为环境预存：缺 pytest-asyncio、mcp 2.x 缺 fastmcp、narrative endpoint 环境项）；比对唯一差异 test_export_action_enum_complete（intent_models 新增 6 个 mobile 动作词后测试期望集未同步）已最小修复并全绿
  - [x] SubTask 9.4: App 用例端到端冒烟：census → IntentHint → dry_run（fake server）→ import 标记 → 执行分流至少一次完整链路演示——scripts/semantic_harness/_90_pipeline/_demo_appium_e2e.py 五步全过，"端到端链路 ✅"

# Task Dependencies
- Task 1 → Task 2 → Task 3-8（3-8 依赖设计结论，相互间按数据流顺序实施）→ Task 9
- Task 3 先行（census 是语义层输入源头），Task 4-7 依赖其产物格式
