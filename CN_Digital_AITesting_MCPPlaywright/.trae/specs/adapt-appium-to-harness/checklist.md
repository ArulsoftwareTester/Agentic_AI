# Checklist

## 阶段一：机制理解

- [ ] 17/17 stage 机制笔记完成（输入/输出 artifact、执行引擎、平台假设文件/行级证据）
- [ ] IntentHints 全生命周期与 lockedStepScript 机制理解无误
- [ ] dry_run_engine 与 precheck 的真实执行方式已弄清
- [ ] 《17-stage 机制笔记 + Appium 差距清单》已产出

## 阶段二：设计

- [ ] 每个缺口有明确决策：复用 / 新增 / 显式跳过（无悬空项）
- [ ] platform 分流点设计覆盖五处：census、dry_run、precheck、import、execute
- [ ] 方案与 IntentHintSchema.cs ↔ intent_models.py 同步约束兼容（SchemaSyncTests 可通过）
- [ ] 测试方案明确（fake server 复用面 + Web 回归面）

## 阶段三：实施

- [x] census 支持 Appium page source（platform 分流，产物格式兼容或显式标注差异）
- [x] standardize/resolver 对 App 用例生成 Appium locator 语义的 IntentHints
- [x] validation/dry_run 按 platform 分流到 appium_executor 12-action 链
- [x] precheck 支持 Appium 分支（含无设备 fake server 预检路径）
- [x] import_postprocess/auto_execute 携带 platform 标记并分流执行
- [x] 文档同步完成（appium-test-flow-reference.md harness 接入章节）

## 阶段四：验收

- [x] appium_server 测试全绿（36 + 新增）——36 passed（tests/appium_server/，fake server 已补 GET /status 路由）
- [x] SchemaSyncTests 9 passed——9 passed / 16 skipped（C# 对照项环境缺失按设计 skip）
- [x] Web 侧 run_pipeline 行为不变（有回归证据）——锚测试 268 passed；全仓 stash 基线对比 failed/error 集合一致（343 failed + 38 errors 均预存/环境性），唯一差异 test_export_action_enum_complete 已修复
- [x] App 用例端到端冒烟跑通完整链路（census → IntentHint → dry_run → import → 执行分流）——_demo_appium_e2e.py 五步全过（census 产物 execution_engine=appium、dry_run 1/1 passed 真实 HTTP 往返、precheck passed、is_app_case/app:// 原样保留、nl_tools_registry platform>0 分流证据行 1127/1139）
- [x] 遵守硬约束：BuiltinVariableManager 唯一变量生成器、PreExec 才写 ResolvedValue、uiautomator2 小写、scroll/swipe 带 percent
  - BuiltinVariableManager：本 spec appium 改动（census/dry_run/precheck/adapter）无任何变量替换逻辑（grep *appium*.py 零命中）——未绕过
  - PreExec ResolvedValue：src/appium_server 无 ResolvedValue 引用——本 spec 不涉及 PreExec 写路径
  - uiautomator2 小写：appium_manager.py L209 + 三处 _default_capabilities 均为小写 "uiautomator2"
  - scroll/swipe percent：appium_executor.py L259/L281 mobile: scrollGesture/swipeGesture 均带 "percent": 0.75，test_dynamic_scroll_rect 4 项测试覆盖
