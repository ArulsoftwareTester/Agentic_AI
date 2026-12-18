# Tasks

- [ ] **Task 1: 存储载体与读写点调研（只读）**
  - [ ] SubTask 1.1: C# 侧——TestPlatformHelper（ResolveFromEntity / MapInputPlatformToKey / PreservePlatformKey / HasPlatformKey）、TestStepSaveMergeHelper P-Platform-Persist（L72-76）、WriteBackBLL PreservePlatformOnWriteBack、TestCaseEntity/EF 迁移列定义（TSC nvarchar(max) 既有列）、OrchestratorEngine ResolveTestPlatform 传递链
  - [ ] SubTask 1.2: Python/前端侧——case_generator_v2.save_cases 盖章（web/app）、case_importer 导入分流与 TSC 生成、resolve_platform_value 统一别名契约、前端 TestSuite.tsx 平台下拉（int 0-4）→ payload

- [ ] **Task 2: 撰写 docs/platform-data-storage-reference.md（CMP 仓）**
  - [ ] SubTask 2.1: 三载体矩阵（载体 / 写入方 / 读取方 / 兜底关系 / 保护机制）
  - [ ] SubTask 2.2: "为什么零 DB 加列"设计决策说明（spec adapt-appium-to-harness 决策溯源 + 若加列的反模式风险：TSC/平台双源不一致、迁移成本、CurrentRunning/RunHistory 冗余副本同步）
  - [ ] SubTask 2.3: 端到端流转图（UI 创建 → TSC 落库 → 执行路由 → harness 导入 → 回写保护）

- [ ] **Task 3: 验收**
  - [ ] SubTask 3.1: 每个结论有文件:行号级代码引用
  - [ ] SubTask 3.2: 零源码改动（仅新增 1 个 docs 文件）
  - [ ] SubTask 3.3: 与既有 spec（adapt-appium-to-harness / fix-appium-runtime-result-contract / unify-platform-alias-contract）结论无矛盾

# Task Dependencies
- Task 1 → Task 2 → Task 3（串行；Task 1 两个子任务可并行调研）
