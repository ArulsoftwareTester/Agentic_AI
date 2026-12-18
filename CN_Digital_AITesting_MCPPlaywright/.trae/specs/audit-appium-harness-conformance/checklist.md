# Checklist

## 原则 1：Harness 定义符合性

- [x] platform 双载体（case JSON 顶层键 + `app://` 兜底）三端语义一致——**部分**：载体机制三端齐备（case_importer.py:585-589 / TestPlatformHelper.cs:47-74 / nl_tools_registry.py:1125），但别名集不一致（中危潜伏缺口）：Python 只认 "app"/"mobile" 且非空即短路，"ios"/"android" 会判 Web（生成源仅产 web/app、执行端仅需 int>0，当前实际触达面≈0）
- [x] 20 ActionLiteral 含 6 个 mobile 动作，Python↔C# schema 无漂移（intent_models.py:49-83 ↔ IntentHintSchema.Generated.cs:21-64 一一对应；IntentHintSchemaTests 191 绿为引用证据，本轮未复跑）
- [x] Appium locator envelope（target.value={"strategy","value"}）+ 5 字段 IntentHints DB envelope 两端一致（case_importer.py:865-871 ↔ OrchestratorModels.cs:282-316；appium_intent_adapter.py:115-137）
- [x] 17-stage 逐 stage 对照表完成：4 适配执行 + 3 适配·部分 + 10 平台无关复用/显式跳过，**无静默按 Web 语义处理**（证据见 tasks.md Task 1.3）

## 原则 2：执行过程同构（平行渠道）

- [x] Web vs App 执行链逐环节对照完成——编排层同构成立（Phase1/2/4 零平台分叉，差异全在渠道层）；**但发现运行时结果消费层断裂（高危，已亲核）**：appium 返回 {"success",...} 而 C# 无条件走脚本契约 → App 步骤副作用执行+误判失败+fallback 二次执行
- [x] C# 引擎 5 处 intent 注入对 web/app 等价（InjectPlatformIntoIntentJson 对 platform=0 字节不变 :2146-2147；注入点 :1903/3531/4013/4557/7564 形态一致）
- [x] MCP 路由对称——输入侧对称（同一 parsed intent，platform 仅路由参数）；输出侧不对称即上述高危缺口（web 返回 file 契约、appium 返回结构化结果，C# 仅消费前者）
- [x] 结果解析/回写/run history 对 app 用例路径完整（decodeActualResult.ts:371-388/449-483 同链、WriteBack 无分叉、run history 无分叉；e2e 5/5 覆盖 harness 侧，运行时全链无 e2e 佐证——与高危缺口互证）

## 原则 3：横向扩展零回归

- [x] 平台分叉点清单完备，守卫显式——主动 grep 复查无清单外分叉；TSC 裸写 16 处仅 3 处涉 TestCase.TSC 且全守卫；低危瑕疵 1 项（WriteBackBLL:161-178 platform=0 时的序列化往返，语义不变）
- [x] platform=0 / 无 platform 全链行为与适配前 diff=0（字节不变证据链：TestPlatformHelper→0、注入首行 return、守卫不触发、锚点 TSC 不写、PreservePlatformKey 无键 no-op）
- [x] 零 DB 加列、零既有 API 契约破坏（Platform 为可选缺省 0 字段）、既有测试全绿（引用 verify-appium-harness-completeness Task 4：build 0 error / IntentHintSchemaTests 191 / C# 12 单测 / CMP 417 / e2e 5/5；本轮未复跑）

## 结论

- [x] 三原则裁决成文——原则1 **partial**（契约与 17-stage 符合 ✅；别名集潜伏不一致 ⚠中）；原则2 **partial**（编排/路由输入/产物同构 ✅；运行时结果消费断裂 ❌高）；原则3 **conformant**（纯增量成立 ✅）
- [x] 缺口分级完成——已接受 4 项（PrecheckRerun App 跳过、iOS 无真机新能力、Site/编辑流无 platform 选择器、harness 平行双轨）；需修复 4 项（高：运行时结果消费契约+二次执行；中：platform 别名集三端统一；低：StepExecutor:2360 注释失实、WriteBack platform=0 序列化往返），均仅记录待后续 spec
