# Tasks

- [x] **Task 1: 三仓现状审计（只读，产出入口矩阵与断点清单）**
  - [x] SubTask 1.1: Web 前端——createTestCase.tsx 提交 payload 含 platform（5 项选项默认 0，handleSubmit 透传）✅；TestSuite.tsx L2791-2805 与 useTestCaseActions.ts L334-348 编辑 payload 缺 platform ❌（Task 2.4 处理）；decodeActualResult.ts appium 信号齐全 ✅
  - [x] SubTask 1.2: C# 持久化链——TestCaseCreateOrUpdateInput 无 Platform 字段（API 边界即丢弃）；TSC 写入点清单：TestStepSaveMergeHelper.MergeWithExisting（返回 incomingRoot，丢顶层键）、TestCaseController L1627/L1659 SyncVariablesFromSteps（全新包装丢键）、L4969（从 existing 复制，安全）、WriteBackBLL L98（覆盖写）、TestCaseService L536（待修）
  - [x] SubTask 1.3: 执行入口矩阵——DirectRun L5973 ✅ / AutoJob L1873 ✅（均直接 engine.ExecuteAsync 继承 plumbing）/ CLI ✅（入队后经队列消费走 engine 路径；CiRunContext.Platform 是 CI 基础设施标识非测试平台，零引用）/ PrecheckRerun ❌（调用 runtime_executability_precheck 为纯 Playwright Web 模块，无 is_app_case/appium 引用；appium_connectivity_precheck.py 无 CLI 入口不可复用 → 需显式跳过 App 用例）
  - [x] SubTask 1.4: Python——appium_manager.py L47-50 读 APPIUM_SERVER_URL/ANDROID_HOME/IOS_WDA_PORT/APPIUM_APPS_DIR，get_or_create_session L93 空 capabilities 有 env 默认链 ✅ C# 注入路径可创建 session
- [x] **Task 2: UI 创建 App 用例 platform 持久化（核心断点修复）**
  - [x] SubTask 2.1: TestCaseCreateOrUpdateInput（实际路径 YiSha.Model\APIInput\Suite）加 Platform 字段（0-4）；TestPlatformHelper.MapInputPlatformToKey 映射 1/2→"app"、3/4→"ios"、0→null
  - [x] SubTask 2.2: 控制器创建分支写锚点 TSC {"steps":[],"platform":"app|ios"}（Base64，Platform>0 时）；更新分支 merge 后 InjectPlatformKey（>0 覆盖、=0 由 preserve 保旧值）；零 DB 加列
  - [x] SubTask 2.3: 全部 TSC 重写点保留 platform 键——MergeWithExisting（PreservePlatformKey，incoming 优先）、SyncVariablesFromSteps 两处（EncodeStepsPreservingPlatform）、WriteBackBLL L98（PreservePlatformOnWriteBack）；核实安全无需改：L4969（从 existing 复制）、TestCaseService L625 调用方（JObject 原位改天然保键）、Dify 标准化两处 L2245/L2311（IsNullOrEmpty 守卫=空槽首次写入，无键可丢）
  - [x] SubTask 2.4: 前端 TestSuite.tsx handleCreateTestCase 加 `platform: values.platform ?? 0`；已知限制（记录）：Site 创建流与全部编辑流表单无 platform 选择器 → 缺省 0，后端语义"0=不修改"保留原值；单测 3 个新增（preserve/prefer-incoming/no-fabrication）全绿
- [x] **Task 3: 执行入口补齐或显式拒绝**
  - [x] SubTask 3.1: PrecheckRerunBLL 显式跳过 App 用例（TestPlatformHelper.ResolveFromEntity>0 → PrecheckResult="skipped"/reason="app_case_not_supported_by_web_precheck"，不写临时 JSON、不触发 Python、不污染 DB；全 App 批次零 Python 调用；新增 2 单测）
  - [x] SubTask 3.2: CliTriggerRunRequest 无 Platform 字段；CiRunContext.Platform（L29）是 CI 基础设施平台标识（非测试平台），零引用 → 结论：不相关，零改动；CLI 入队后经队列消费走 engine.ExecuteAsync 继承 platform plumbing
- [x] **Task 4: 端到端回归验证**
  - [x] SubTask 4.1: `dotnet build YiShaAdmin.sln` 0 Error；schema 同步守卫实际类名为 IntentHintSchemaTests（非 SchemaSyncTests），191 Pass / 0 Fail / 0 Skip（跨仓 schema 文件命中，预存认知中的 skip 未发生）
  - [x] SubTask 4.2: CMP 仓库 appium 相关 16 个测试文件 417 passed / 0 failed / 0 skipped；e2e 冒烟 _demo_appium_e2e.py 5/5（census→dry_run→precheck→import 标记→执行分流）
  - [x] SubTask 4.3: 新增 TestPlatformHelperTests 7 个（TSC Base64 platform:"app"→1、"ios"→2、"web"→0、app:// 兜底→1、非法 TSC→0 不抛、MapInputPlatformToKey 全映射）全绿

# Task Dependencies
- Task 1 → Task 2/3（实施依赖审计结论）→ Task 4（验收依赖全部实施完成）
- Task 2 与 Task 3 相互独立，可并行
