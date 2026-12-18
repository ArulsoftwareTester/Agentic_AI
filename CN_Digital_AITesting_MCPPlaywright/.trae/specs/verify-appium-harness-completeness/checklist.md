# Checklist

## 审计（Task 1）

- [x] 前端提交 payload 含 platform 字段（明确定论：createTestCase.tsx 已透传；TestSuite.tsx/useTestCaseActions.ts 编辑流缺失，丢失层=前端编辑 payload + C# API 输入模型两层）
- [x] TSC JSON 全部写入点清单完成，每点标注是否保 platform 键（MergeWithExisting ❌ / SyncVariablesFromSteps L1627/L1659 ❌ / L4969 ✅ / WriteBackBLL L98 ❌ / TestCaseService L536 待修）
- [x] 四条执行入口（DirectRun/AutoJob/PrecheckRerun/CLI）platform 到达性矩阵完成（DirectRun ✅ / AutoJob ✅ / CLI ✅ / PrecheckRerun ❌ 需显式跳过）
- [x] appium_manager 空 capabilities 默认值链确认（C# 注入路径可创建 session）

## 核心修复（Task 2）

- [x] 创建 Android Native 用例后 TSC JSON 顶层含 "platform": "app"（创建分支锚点 TSC {"steps":[],"platform":"app"} Base64；MapInputPlatformToKey 单测覆盖 1/2→"app"）
- [x] 创建 iOS 用例后 TSC JSON 顶层含 "platform": "ios"（3/4→"ios" 单测覆盖）
- [x] platform=0 用例 TSC 不受影响（Web 行为不变；0→MapInputPlatformToKey 返回 null 不注入，创建分支保持 TestStepComplete=null 与既有行为一致）
- [x] 所有 TSC 重写点保留 platform 键（无静默丢弃）——修改 5 处：MergeWithExisting / SyncVariablesFromSteps ×2 / WriteBackBLL / 更新分支 InjectPlatformKey；核实安全 3 处：L4969（existing 复制）、TestCaseService L625 调用方（JObject 原位改）、Dify 标准化 L2245/L2311（空槽首次写入无键可丢）
- [x] ResolveTestPlatform 对 UI 创建的 App 用例返回正确值（TestPlatformHelperTests 7/7：app→1、ios→2、web→0、app:// 兜底、非法 TSC 不抛）

## 入口覆盖（Task 3）

- [x] PrecheckRerunBLL 有明确结论与处理（显式跳过：App 用例记 skipped/app_case_not_supported_by_web_precheck，不进临时 JSON、不触发 Python、不写 DB；新增 2 单测 24/24 绿）
- [x] CliRunBLL.Platform 有明确结论（CliTriggerRunRequest 无 Platform 字段；CiRunContext.Platform 是 CI 基建平台标识非测试平台、零引用 → 不相关，零改动；CLI 入队经队列消费走 engine.ExecuteAsync 继承 plumbing）
- [x] 无任何入口会静默将 App 用例路由到 Playwright（DirectRun/AutoJob/CLI 均 engine inputs["platform"] plumbing；PrecheckRerun 仅预检且显式跳过；引擎侧 StartUrl 预导航守卫 + NavigateRetry 守卫双保险）

## 验收（Task 4）

- [x] C# build 0 error
- [x] SchemaSyncTests C# 对照全过（实际类名 IntentHintSchemaTests：191 Pass / 0 Fail / 0 Skip，schema 无漂移）
- [x] Python appium_server + semantic_harness appium 套件全绿（16 文件 417 passed / 0 failed）
- [x] e2e 冒烟 5/5（census→dry_run→precheck→import→执行分流）
- [x] Web 与 App 用例路由完整性结论成文（本文件勾选 + 最终报告）
