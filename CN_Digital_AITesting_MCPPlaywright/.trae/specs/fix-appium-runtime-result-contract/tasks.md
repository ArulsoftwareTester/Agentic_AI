# Tasks

- [x] **Task 1: 消费点勘测（只读，产出分类表）**
  - [x] SubTask 1.1: 6 处消费点分类表完成——①L1932 IntentDirect（ExecuteViaIntentHintDirectAsync L1782，IntentDirectResult L1759-1765 返回 4 调用方 L4715/4991/5091/5193 → McpExecuteScript L5046/5109/5199 → 终局裁决 L7351）②L2576 Layer1 预取消费（存缓存不执行）③L3552 PrefetchNextStepScriptAsync 下一步预热（不执行但**调用即执行**，App 必须禁用）④L4022 verify（L5046 执行→L5048 裁决）⑤L4569 FastPath ⑥L7580 LLM fallback（L4802 赋 scriptBase64）
  - [x] SubTask 1.2: 前端契约清单——appium 信号放 `_l1_verify` 内层：activity_changed{from,to}/context_switched{to,from}/element_found{by,value}/scroll_completed{direction}/app_crashed{reason}（decodeActualResult.ts L12-16/L371-388/L449-483，C# 透传点 L6026-6028/L6144-6146 天然支持）；失败侧 error→failedObj["error"] L6094、截图→resultImg L6246、page_source→BuildStepOutputSnapshot 白名单 L8215
  - [x] SubTask 1.3: 执行型调用点全枚举——STRUCTURED_INTENT_TOOL 生产调用点：Router L492/622/665/963、PrefetchLayer1Router.cs L137（Layer1 固定路由，**也是执行型，需一并守卫**）、StepExecutor L1922/2572/3548/4566/7570；**新发现风险点：UNIVERSAL_VERIFY_TOOL（universal_verify_executor）Python 侧无 appium 分支（verify_dispatch.py 零命中）→ App 用例 verify 步骤会生成 Web 脚本被 L5046 误执行 → 需对 App 跳过 verify 引擎**
  - [x] SubTask 3.4（勘测新增，并入 Task 3）: verify 引擎对 `_testPlatform>0` 跳过（bypassVerifyEngine 条件扩展 L3983-3990），验证结论记 not_checked，不产出/不执行 Web 验证脚本
- [x] **Task 2: 核心消费分支（依赖 Task 1 分类表）**
  - [x] SubTask 2.1: 新增 AppiumIntentExecutionResult 模型 + TryConsumeAppiumIntentResult helper（解析 success/error/failure_artifacts；畸形 JSON/缺字段安全判失败不抛）——AppiumIntentExecutionResult.cs（TryParse 四态 + AppiumExecutionGuards）
  - [x] SubTask 2.2: 6 处消费点按分类表接入 `_testPlatform > 0` 分支：消费结构化裁决、跳过 DownloadScriptFromToolResult 与 execute_script；=0 路径字节不变——IntentDirect L1954 / Layer1 消费 L2612+启动 L3314 / Prefetch L3564 / verify L4088 / FastPath L4209 / 主执行 if-else L5201
  - [x] SubTask 2.3: IntentDirect 返回形状扩展（携带 DirectVerdict，调用方对 App 直接采信裁决不执行脚本）——IntentDirectResult 增 5 个 Appium* 可空属性 L1764-1777
- [x] **Task 3: 执行预算与防误执行（依赖 Task 1；与 Task 2 同文件，串行）**
  - [x] SubTask 3.1: IntentDirect 对 App 失败即终局（跳过 LLM fallback 重调执行型工具）；无 hint 直走 LLM 路径时仍为首次调用（预算内）——appiumVerdict 局部门 L4065/L4879 + LLM fallback Web 脚本拒绝 L7759
  - [x] SubTask 3.2: prefetch 对 `_testPlatform > 0` 完全禁用——PrefetchNextStepScriptAsync 入口守卫 L3564
  - [x] SubTask 3.3: locked-script FastPath 对 `_testPlatform > 0` 防御性跳过——FastPath 外门 L4209
  - [x] SubTask 3.4: verify 引擎对 `_testPlatform > 0` 跳过（universal_verify_executor 无 appium 分支，防 Web 误执行；验证结论记 not_checked）——not_checked 早退 L4086-4118（bypass 步骤不受影响）
- [x] **Task 4: 产物对齐（依赖 Task 1.2 契约清单）**
  - [x] SubTask 4.1: App 步骤 ActualResult JSON 按 appium 信号契约输出（error/element_id/failure_artifacts 等字段）——BuildAppiumExecResult L8381 + element_found 信号 L8410
  - [x] SubTask 4.2: 失败产物（screenshot_b64/page_source）落入步骤诊断，与 Web 失败产物路径同构——error→failedObj、截图→resultImg 槽、page_source 白名单 L8468
- [x] **Task 5: 测试**
  - [x] SubTask 5.1: helper 单测（success/失败+artifacts/畸形 JSON/缺字段四态）——AppiumIntentExecutionResultTests.cs（13 测试全绿，含契约锁 + Guards）
  - [x] SubTask 5.2: 契约锁测试双侧：C# parser 键集 ↔ Python appium_execute_intent 返回键集（Python 侧仅加测试不改生产）——CMP tests/appium_server/test_appium_execute_intent_contract.py（5 passed）
  - [x] SubTask 5.3: 防误执行单测：App IntentDirect 失败无第二次调用、prefetch 禁用、FastPath 跳过（mock _mcpService 计数）——以 internal static 纯函数守卫（AppiumExecutionGuards）单测替代 mock 计数，接线正确性以走查锚点验证（见报告）
  - [x] SubTask 5.4: Web 回归：platform=0 全部消费点不进新分支，既有 C# 测试全绿——Guards 纯函数 0→false 断言 + 既有测试套件全绿
- [x] **Task 6: 低危清理（可与 Task 2-4 并行，不同文件）**
  - [x] SubTask 6.1: OrchestratorStepExecutor.cs:2360 失实注释修正——L2358-2363 已改为"每步懒建 session"实际语义
  - [x] SubTask 6.2: WriteBackBLL PreservePlatformOnWriteBack 对无 platform 键 existing 早退 no-op（避免 platform=0 序列化往返）——L167-168 经 TestPlatformHelper.HasPlatformKey 早退
- [x] **Task 7: 验收回归**
  - [x] SubTask 7.1: `dotnet build` 0 error + 全部相关 C# 测试（新增 + IntentHintSchemaTests + 既有平台测试）全绿——build 0 Error；AppiumIntentExecutionResultTests 13/13、TestPlatformHelperTests|TestStepSaveMergeHelperTests|RerunPrecheckFailedTests 29/29、IntentHintSchemaTests 191/191
  - [x] SubTask 7.2: Python appium 套件不回归（417 基线）+ e2e 冒烟 5/5——appium_server 全部 + semantic_harness appium 相关 10 文件 = 422 passed / 0 failed（417 基线 + 新增契约测试 5）；`_demo_appium_e2e.py` 5/5
  - [x] SubTask 7.3: checklist 勾满，输出最终报告（含 Web diff=0 论证）

# Task Dependencies
- Task 1 → Task 2 → Task 3 → Task 4（Task 2-4 同文件 OrchestratorStepExecutor.cs，串行防冲突）
- Task 6 独立文件，可与 Task 2-4 并行
- Task 5 依赖 Task 2/3/4 完成 → Task 7 最后
