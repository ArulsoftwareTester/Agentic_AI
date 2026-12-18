# Tasks

- [ ] **Task 1**: 逐 stage 调研（只读源码，按 STAGE_ORDER 顺序）
  - [ ] SubTask 1.1: Stage 1-3（source_probe / entity_classification / cq_quality_assurance）：源码层探针与实体/CQ 质量
  - [ ] SubTask 1.2: Stage 4-7（runtime_census / semantic_builder / semantic_finalize / ontology_audit）：DOM census 与语义层构建的 Web 耦合点
  - [ ] SubTask 1.3: Stage 8-11（case_generator / scenario_coverage_check / standardize / resolver）：用例生成与 IntentHint 精炼的平台相关性
  - [ ] SubTask 1.4: Stage 12-15（whole_case_validation / validation / capabilitygap_processing / precheck）：预检与 dry_run 的浏览器依赖
  - [ ] SubTask 1.5: Stage 16-17（import_postprocess / auto_execute）：导入与执行入队的平台耦合

- [ ] **Task 2**: 撰写 `docs/web-vs-appium-unification-analysis.md`
  - [ ] SubTask 2.1: 17 个 stage 逐段固定模板分析（职责/产物 → Web 实现 → Appium 现状 → 三分类结论）
  - [ ] SubTask 2.2: 总体分层结论（数据/模型层、探测/执行层、交互层各自的统一可行性）
  - [ ] SubTask 2.3: 可统一项落地建议 + 不可统一项双轨边界设计 + 反模式风险提示

- [ ] **Task 3**: 验收
  - [ ] SubTask 3.1: 17/17 stage 无遗漏，每个结论有代码引用（文件/方法级）
  - [ ] SubTask 3.2: 结论与既有 spec（add-appium-driver / audit-appium-flow-gaps / add-fake-appium-server-tests）无矛盾
  - [ ] SubTask 3.3: 零源码改动（仅新增 1 个 docs 文件）

# Task Dependencies
- Task 1 → Task 2 → Task 3（串行；Task 1 五个子任务可按 stage 组并行调研）
