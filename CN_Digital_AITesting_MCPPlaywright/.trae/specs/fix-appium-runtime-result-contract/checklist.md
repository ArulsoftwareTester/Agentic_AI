# Checklist

## 核心修复

- [x] TryConsumeAppiumIntentResult 解析 {"success","error","failure_artifacts"}，畸形 JSON/缺字段安全判失败不抛——AppiumIntentExecutionResult.TryParse 四态单测覆盖（TryParse_* 8 例）
- [x] 6 处消费点逐点验证：_testPlatform>0 走结构化裁决并跳过脚本下载/execute_script；=0 原路径字节不变——IntentDirect L1954 / Layer1 消费 L2612+启动 L3314 / Prefetch L3564 / verify L4088 / FastPath L4209 / 主执行 if-else L5201（Task 7 走查清单逐点确认）
- [x] App 步骤 success=true → 裁决 passed，动作全程仅执行一次——IntentDirectResult.AppiumVerdict="passed"（L1764-1777），4 调用方 L4715/4991/5091/5193 直采裁决
- [x] App 步骤 success=false → 裁决 failed，error 与 failure_artifacts 进入诊断/ActualResult——BuildAppiumExecResult L8381：error→failedObj["error"]、截图→resultImg 槽（L6246）、page_source→诊断白名单（L8468）

## 防二次执行

- [x] App IntentDirect 失败即终局：无第二次执行型工具调用——appiumVerdict 局部门 L4065/L4879，仅传输层错误（toolResult.IsSuccess=false）保留 null；LLM fallback 拒执行 Web 脚本 L7759/L7774
- [x] prefetch 对 App 完全禁用（步骤 N 执行期间无 N+1 调用）——PrefetchNextStepScriptAsync 入口守卫 L3564 + Layer1 启动守卫 L3314 + Layer1 消费守卫 L2612（三道）
- [x] locked-script FastPath 对 App 跳过——ShouldSkipLockedScript 守卫 L4822-4836（Warn 日志 + scriptBase64 保持空改走 IntentDirect）+ ShouldSkipFastPath L4209
- [x] C# 全部执行型工具调用点已枚举，无其他"执行但无消费/重复执行"点——Router L492/622/665/963、PrefetchLayer1Router L137、StepExecutor L1922/2572/3548/4566/7570 全覆盖；verify 引擎 bypass L4086-4118（universal_verify_executor 无 appium 分支，App 记 not_checked）

## 产物与契约锁

- [x] App 步骤 ActualResult appium 信号字段与 decodeActualResult.ts 契约一致——成功侧 _l1_verify 内层 element_found{by,value}（L8410，不伪造其它信号）；失败侧 error/screenshot_b64/page_source 落位与 L12-16/L371-388/L449-483 契约对齐
- [x] 契约锁测试双侧生效：C# parser 键集 ↔ Python appium_execute_intent 键集，漂移即失败——C# ContractLock_* 3 例 + CMP tests/appium_server/test_appium_execute_intent_contract.py 5 passed（顶层键集 {success, element_id, error, failure_artifacts, fallback}，fallback 为 self_healing 附加键）

## 回归与清理

- [x] platform=0 全部消费点行为与修复前 diff=0（逐点论证成文）——所有新分支均以 `_testPlatform > 0`（或纯函数 testPlatform>0）为门；Guards_WebPlatform_Zero_NeverSkips 断言 + 走查逐点行号清单确认 =0 路径不进任何新分支；WriteBack 无 platform 键场景直接返回原串
- [x] build 0 error + 既有 C# 测试全绿 + Python 417 基线/e2e 5/5 不回归——dotnet build 0 Error；AppiumIntentExecutionResultTests 13/13、既有平台测试 29/29、IntentHintSchemaTests 191/191；Python appium 口径 422 passed / 0 failed（417 基线 + 新增 5 契约测试）；e2e 5/5
- [x] OrchestratorStepExecutor.cs:2360 注释修正——L2358-2363 改为"每步懒建 session"实际语义
- [x] WriteBackBLL preserve 无 platform 键早退 no-op——TestPlatformHelper.HasPlatformKey（L131-147）+ WriteBackBLL L167-168 早退返回 incoming 原串

# 验收证据（Task 7，2026-09-23）

| 项目 | 结果 |
|---|---|
| dotnet build YiShaAdmin.sln | 0 Error |
| AppiumIntentExecutionResultTests | 13/13 passed |
| TestPlatformHelperTests + TestStepSaveMergeHelperTests + RerunPrecheckFailedTests | 29/29 passed |
| IntentHintSchemaTests | 191/191 passed |
| Python appium_server + semantic_harness appium 相关 | 422 passed / 0 failed（417 基线 + 新增契约 5） |
| e2e 冒烟 _demo_appium_e2e.py | 5/5 |

已知异常（与本修复无关，记录不处理）：全量 Python 5357 中 18F/9E 为既有环境/漂移问题（mcp 2.x 与 FastMCP v1 API 不兼容、WindowsPath 环境问题、P71-Guard 既有断言漂移）。改动均未 commit。
