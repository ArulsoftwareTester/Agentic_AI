# Appium 运行时结果消费契约修复 Spec（fix-appium-runtime-result-contract）

## Why

`audit-appium-harness-conformance` 审计发现高危缺口：`STRUCTURED_INTENT_TOOL` 对 platform>0 **直接执行**动作并返回结构化结果 `{"success","element_id","error","failure_artifacts"}`（nl_tools_registry.py:1126-1141、appium_executor.py:168-169），而 C# 六处消费点无条件走 Web 脚本契约（`DownloadScriptFromToolResult`，OrchestratorStepExecutor.cs :1932/:2576/:3552/:4022/:4569/:7614）。后果：App 步骤动作已被副作用执行 → C# 判 "script download empty" 失败 → LLM fallback 再次调用执行型工具 → **设备动作二次执行 + 步骤误判失败**。App 用例经 DirectRun/AutoJob 的运行时链路无法正确执行。

## 根因

平台分叉只做了一半：输入侧（intent 注入路由）有 platform 分支，输出侧（结果消费）没有。根因是 `STRUCTURED_INTENT_TOOL` 在两平台下语义不同（Web=生成脚本待执行，App=直接执行），而 C# 只按 Web 语义消费。

## What Changes

- OrchestratorStepExecutor 新增 Appium 结构化结果消费 helper：解析 `{"success","error","failure_artifacts"}` 为步骤裁决（畸形 JSON/缺字段安全判失败，不抛异常）
- 全部 STRUCTURED_INTENT_TOOL 结果消费点按 `_testPlatform` 分支：>0 消费结构化裁决并**跳过**脚本下载与 execute_script；=0 保持现有脚本契约路径字节不变
- **执行型调用预算（防二次执行）**：App 每步骤单次尝试内至多一次执行型工具调用——IntentDirect 失败即终局（跳过 LLM fallback 重调）；prefetch（下一步预热）对 App 完全禁用（防止提前执行步骤 N+1）；locked-script FastPath 对 App 防御性跳过（App 用例本不应有缓存脚本）
- 失败产物落诊断：`failure_artifacts`（screenshot_b64/page_source）与 error 进入步骤诊断/ActualResult，字段对齐 decodeActualResult.ts 的 appium 信号契约（:371-388/:449-483）
- 契约锁测试：C# parser 键集 ↔ Python `appium_execute_intent` 返回键集双侧测试锁定（仿 IntentHintSchemaTests 防漂移模式）；Python 生产行为零变更
- 低危清理：OrchestratorStepExecutor.cs:2360 失实注释修正（"session established by Phase2" 实为每步懒建）；WriteBackBLL preserve 对无 platform 键的 existing 早退 no-op

## Non-goals（不在本 spec 范围）

- platform 别名集三端统一（audit 中危项，`ios`/`android` 被 Python is_app_case 拒收）→ 独立后续 spec
- App 用例的 LLM 重规划式自愈：appium_executor 内置 self-healing（_locate_with_self_healing）是唯一自愈层
- iOS 真机新能力、Appium server/capabilities 语义变更

## Impact

- Affected specs：audit-appium-harness-conformance（高危缺口来源）、verify-appium-harness-completeness（既有 plumbing 不变）
- Affected code：
  - C#：OrchestratorStepExecutor.cs（6 消费点 + IntentDirect/prefetch/FastPath 分支 + helper）、新模型文件（AppiumIntentExecutionResult）、WriteBackBLL.cs（早退）
  - 前端：零改动（decodeActualResult.ts 仅作为契约对齐依据）
  - Python：零生产行为变更（仅新增契约锁测试）

## ADDED Requirements

### Requirement: 平台感知的结果消费

所有 STRUCTURED_INTENT_TOOL 结果消费点 SHALL 按 `_testPlatform` 分支：>0 时解析结构化结果作为步骤裁决并跳过脚本下载/execute_script；=0 时保持现有脚本契约路径（字节级不变）。

#### Scenario: App 步骤成功
- **WHEN** App 用例步骤的 STRUCTURED_INTENT_TOOL 返回 `{"success": true}`
- **THEN** 步骤裁决 = passed；无脚本下载、无 execute_script 调用；该动作全程仅执行一次

#### Scenario: App 步骤失败
- **WHEN** 返回 `{"success": false, "error": "...", "failure_artifacts": {"screenshot_b64":..., "page_source":...}}`
- **THEN** 步骤裁决 = failed；error 与 failure_artifacts 进入步骤诊断/ActualResult（字段与 decodeActualResult.ts appium 信号契约一致，前端可渲染）

#### Scenario: Web 路径不变
- **WHEN** platform=0 用例执行
- **THEN** 全部消费点走原路径，行为与修复前 diff=0

### Requirement: 执行型调用预算（防二次执行）

对 `_testPlatform > 0`：每步骤单次尝试内 SHALL 至多一次执行型工具调用；IntentDirect 失败后 SHALL NOT 经 LLM fallback 再调用执行型工具；prefetch 对 App SHALL 禁用；locked-script FastPath 对 App SHALL 跳过。

#### Scenario: 无重执
- **WHEN** IntentDirect 的 Appium 调用返回 success=false
- **THEN** 不发起第二次 STRUCTURED_INTENT_TOOL 调用，步骤终局失败并记录 error

#### Scenario: 无预执行
- **WHEN** App 用例步骤 N 执行
- **THEN** 全程无针对步骤 N+1 的 prefetch 调用

### Requirement: 契约锁定

C# 结果解析键集与 Python `appium_execute_intent` 返回键集 SHALL 由双侧测试锁定，键集漂移即测试失败。

#### Scenario: 漂移检测
- **WHEN** Python 端新增/删除返回字段而 C# 未同步
- **THEN** 契约锁测试失败并指出差异字段
