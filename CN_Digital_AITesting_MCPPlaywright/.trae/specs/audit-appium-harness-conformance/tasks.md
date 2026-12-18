# Tasks

- [x] **Task 1: 原则 1 审计——Harness 定义符合性**
  - [x] SubTask 1.1: platform 双载体三端——载体机制一致（顶层键+app:// 兜底三端齐备：case_importer.py:585-589 / TestPlatformHelper.cs:47-74 / nl_tools_registry.py:1125），但**别名集不一致（中）**：C# 认 "ios"/"android"，Python is_app_case 与 batch_standardizer._normalize_prompt_platform（:846-855）只认 "app"/"mobile" 且 platform 非空即短路 → "ios"/"android" 字符串会被判 Web（潜在面：生成源 case_generator_v2.py:6609-6633 仅产 web/app，执行端仅需 int>0，故为潜伏缺口）
  - [x] SubTask 1.2: IntentHints 契约一致——20 ActionLiteral 含 6 mobile（intent_models.py:49-83 ↔ IntentHintSchema.Generated.cs:21-64 一一对应，生成器防漂移）；5 字段 envelope（case_importer.py:865-871 ↔ OrchestratorModels.cs:282-316）；locator target.value={"strategy","value"} 写入/消费两端一致（appium_intent_adapter.py:115-137 白名单）
  - [x] SubTask 1.3: 17-stage 对照表完成（STAGE_ORDER run_pipeline.py:1034-1052 核实）——4 平台适配执行（census:3308/standardize:2189-2223/dry_run:6385-6401/precheck:7687-7706）、3 平台适配·部分（semantic_finalize 模板门放行+intent_hints 门 BLOCKING:3664-3689、resolver app:// 分支:8948-8951、import_postprocess app:// 原样落库:655-665+executor_extender 显式跳过:8407-8416）、其余平台无关复用；**无静默按 Web 处理项**
- [x] **Task 2: 原则 2 审计——执行过程同构（平行渠道）**
  - [x] SubTask 2.1: 编排骨架同构成立——四入口同源（TestCaseController:5988/PostTestCaseToAIAgentJob:1851/EnqueueService:121/PrecheckRerun 显式跳过）；Phase1/2/4 全文无 platform 引用（唯一注入点 CaseExecutionOrchestrator.cs:479）；分叉全部在步骤渠道层（5 注入+2 守卫）；仅 App 独有环节=PrecheckRerun 跳过（已文档化）
  - [x] SubTask 2.2: 路由对称——输入侧对称成立（InjectPlatformIntoIntentJson web 字节不变 :2146-2147；nl_tools_registry:1126 分流）；**输出侧不对称（高，已亲核证实）**：appium_execute_intent 返回 {"success","element_id","error","failure_artifacts"}（appium_executor.py:168-169），C# 无条件走脚本契约 DownloadScriptFromToolResult（OrchestratorStepExecutor.cs:1932，LLM fallback 同 :2576/3552/4022/4569/7614），全文件 _testPlatform 比较仅 2 处守卫（:2362/:2765），无 success/failure_artifacts 消费代码 → App 步骤运行时：设备动作已执行（副作用）→ C# 判 "script download empty" 失败 → LLM fallback 再调同工具二次执行 → 步骤误判失败。低：StepExecutor.cs:2360 注释失实（"session established by Phase2" 实为每步懒建 nl_tools_registry.py:1133）
  - [x] SubTask 2.3: 产物/回写同构——decodeActualResult.ts:371-388/449-483 Appium 五信号与 Playwright 同解析链；WriteBackBLL 平台无行为分叉；run history 无分叉（CaseExecutionOrchestrator.cs:490-498）；e2e 5/5 覆盖 harness 侧（census/dry_run/precheck/标记/分流），运行时 C#→MCP→Appium 全链无 e2e 佐证（与高缺口一致）
- [x] **Task 3: 原则 3 审计——横向扩展零回归**
  - [x] SubTask 3.1: 分叉点守卫完备——主动 grep 复查（C# 全仓 appium/app://、CMP is_app_case|platform 全命中归类）：无清单外分叉；TSC 裸写 16 处仅 3 处写 TestCase.TSC 且全守卫（RunHistory.TSC 不参与路由）；nl_tools_registry:1126=0 显式 "unchanged"、action_codegen.py:129-135 >0 拒绝 sync codegen。低：WriteBackBLL.cs:161-178 对 platform=0 用例仍做 decode→reserialize 往返（键集/语义不变，非紧凑原串可能字节级变化）
  - [x] SubTask 3.2: Web 默认路径 diff=0——TestPlatformHelper 无键/未知→0 永不抛；platform=0 时注入首行 return 字节不变（:2146）、守卫不触发、PrecheckRerun 全走 Web、锚点 TSC 不写（TestPlatformHelper.cs:95-97）；PreservePlatformKey 双方无键=严格 no-op（:154-161）
  - [x] SubTask 3.3: 回归证据引用——build 0 error、IntentHintSchemaTests 191、C# 平台单测 12 绿、CMP 417 绿、e2e 5/5（引自 verify-appium-harness-completeness Task 4，本轮未复跑，诚实标注）；零 DB 加列（TestCaseEntity 无新列，Platform 仅 APIInput 可选字段 :69）；前端 createTestCase.tsx:208-218 提交行为未变
- [x] **Task 4: 结论成文与缺口分级**
  - [x] SubTask 4.1: 三原则裁决——原则1 partial（契约/17-stage 符合，别名集潜伏不一致）；原则2 partial（编排/路由/产物同构成立，运行时结果消费层断裂）；原则3 conformant（纯增量成立，仅 2 个低危序列化层瑕疵）
  - [x] SubTask 4.2: 缺口分级——已接受缺口 4 项（PrecheckRerun App 跳过、iOS 无真机新能力、Site/编辑流无 platform 选择器、harness 平行双轨）；**新发现需修复：高 1（运行时结果消费契约断裂+二次执行风险）、中 1（platform 别名集三端不一致）、低 2（StepExecutor:2360 注释失实、WriteBack platform=0 序列化往返）**——均仅记录，供后续 spec 决策
  - [x] SubTask 4.3: checklist 全勾，最终审查报告已输出

# Task Dependencies
- Task 1/2/3 相互独立，可并行 → Task 4（汇总依赖全部审计完成）
- 全程只读；若审计发现需修复缺口，仅记录不实施
