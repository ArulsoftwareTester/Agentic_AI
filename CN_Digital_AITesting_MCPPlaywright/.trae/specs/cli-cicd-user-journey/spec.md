# CLI CI/CD Integration & User Journey Spec

## Why
DevOps Engineer 不在终端里 debug。他们的工作流是：CI 失败 → 拿到 Web URL → 扔给开发 → 开发在 Web UI 里看截图/日志/变量。CLI 必须成为"通往 Web UI 的桥梁"，而非独立的分析工具。调研显示 91% 遇到 CI 失败首选在 Web UI 查看详情，77% 认为"开箱即用模板"是选择工具的第一标准。本 Spec 以"复制 YAML 就能用"为最高原则，确保 5 分钟从零到跑通。

## What Changes
- **P0** 新增 CI/CD Pipeline Templates：Azure DevOps / GitHub Actions / GitLab CI 的 YAML 模板（简单版 + 完整版 + 带通知版）
- **P0** 增强 `results` / `run` 命令输出：每个 failed case 直接打印可点击 Web URL
- **P0** 后端增强 `/Cli/Run/{batchRunId}/Results` API：返回 Web URL 和 commit 关联
- **P0** Web UI 新增"一键创建 CI/CD Key"入口：确保 API Key 获取不超过 1 分钟
- **P0** `--wait` 模式心跳保活机制：防止 CI 系统因无日志输出超时 kill
- **P1** 新增 `mcp-test open` 命令：直接打开浏览器到 failed case 的 run history（含 WSL/远程回退）
- **P1** CLI 运行自动携带 commit 信息：关联 CI/CD 上下文到 run history
- **P1** 增强 `report` 命令：HTML 报告嵌入 Web UI deep link，JUnit 报告嵌入 URL 属性
- **P2** `mcp-test analyze` 降级为轻量摘要：仅输出失败分类 + Web URL，不做终端内深度分析
- 增强 `CaseResult` 模型：添加 `WebUrl`、`CommitSha`、`Branch` 字段
- 增强 `CliBatchResultModel`：添加 `WebUrl`、`ProjectId` 字段
- **BREAKING**: `CaseResult` 新增字段 `WebUrl`（CLI 旧版本不兼容）

## Impact
- Affected specs: CLI 命令体系、CI/CD 集成、报告生成、Web UI Deep Link、API Key 管理
- Affected code: McpTest.Cli (Commands, Models, ApiClient, CiDetector, PollingEngine, Reporters)；后端 CliController、CliRunBLL、BatchRunEntity；前端 RunResultsPanel、Settings/Profile 页面

## Priority Classification

| Priority | Feature | Rationale |
|----------|---------|-----------|
| P0 | CI/CD Pipeline Templates | 没有模板，他们根本不会开始。77% 以模板为第一选择标准 |
| P0 | Web URL in CLI output | 91% 首选在 Web UI 查看详情，78% 会复制 URL 发给团队 |
| P0 | One-Click CI Key Creation | API Key 获取超过 1 分钟，"5 分钟跑通"承诺失效 |
| P0 | Wait-mode heartbeat | CI 系统 10 分钟无日志会 kill，30 分钟测试必断 |
| P1 | `mcp-test open` command | 懒人友好，比复制 URL 再打开浏览器快一步 |
| P1 | Commit association | 需要知道哪个 commit 导致了失败，历史可追溯 |
| P1 | HTML/JUnit report with links | 报告中嵌入链接，分享给开发更方便 |
| P2 | `mcp-test analyze` | 终端内分析价值有限，降级为轻量摘要 + Web URL 引导 |

## ADDED Requirements

### Requirement: One-Click CI/CD Key Creation (P0)
系统 SHALL 在 Web UI 中提供"一键创建 CI/CD 专用 API Key"入口，确保 DevOps Engineer 能在 1 分钟内自助完成，无需后台审批。

#### Scenario: Web UI 创建 CI Key
- **WHEN** DevOps Engineer 在 Web UI 的 Settings > API Keys 页面点击 "Generate CI/CD Key"
- **THEN** 系统立即生成一个 scoped API Key（仅限 CLI 操作权限：run、status、results、report）
- **AND** Key 以掩码形式展示一次，用户可复制
- **AND** Key 自动标记为 "CI/CD Service Account" 类型，与用户个人 Key 区分
- **AND** 整个流程不超过 3 次点击，无需审批

#### Scenario: CI Key 权限隔离
- **WHEN** 使用 CI/CD Key 调用 API
- **THEN** 该 Key 仅允许 CLI 相关操作（/Cli/* 路由）
- **AND** 不允许 Web UI 管理操作（创建/删除项目、修改配置等）

### Requirement: CI/CD Pipeline Templates (P0)
系统 SHALL 提供主流 CI/CD 平台的 pipeline 模板，确保用户 5 分钟内从零到跑通。每个平台提供 3 个版本：Simple / Full / With Notifications。

#### Scenario: Azure DevOps pipeline 模板
- **WHEN** 企业用户在 Azure DevOps 中配置 pipeline
- **THEN** 复制 `templates/azure-pipelines-simple.yml` 到仓库根目录
- **AND** 仅需配置 3 个变量：`MCP_TEST_SERVER`、`MCP_TEST_API_KEY`、`MCP_TEST_PROJECT`
- **AND** pipeline 自动在部署后执行 locked cases by module
- **AND** pipeline 失败时在日志中输出 failed cases 的 Web URL 列表
- **AND** pipeline 产出 JUnit 报告作为 test result attachment

#### Scenario: GitHub Actions workflow 模板
- **WHEN** 企业用户在 GitHub Actions 中配置 workflow
- **THEN** 复制 `templates/github-actions-mcp-test.yml` 到 `.github/workflows/`
- **AND** 配置 repository secrets：`MCP_TEST_API_KEY`
- **AND** workflow 失败时在 job summary 中输出 failed cases 摘要和 Web URL

#### Scenario: GitLab CI 模板
- **WHEN** 企业用户在 GitLab CI 中配置 pipeline
- **THEN** 复制 `templates/gitlab-ci.yml` 内容到 `.gitlab-ci.yml`
- **AND** 配置 CI/CD variables：`MCP_TEST_SERVER`、`MCP_TEST_API_KEY`
- **AND** pipeline 失败时输出 Web URL 列表

#### Scenario: 模板注释清晰度
- **WHEN** DevOps Engineer 打开模板文件
- **THEN** 每个配置项都有详细注释说明用途
- **AND** 文件顶部有 Quick Start 指引（3 步完成配置）
- **AND** 关键配置项标注 [REQUIRED] / [OPTIONAL]
- **AND** 模板中包含 API Key 获取指引：`# Get your API Key: https://your-copilot.company.com/settings/api-keys`

### Requirement: Web URL in CLI Output (P0)
系统 SHALL 在 CLI 输出中直接显示 Web URL，确保 DevOps Engineer 能快速跳转到 Web UI 或复制 URL 发给开发。

#### Scenario: run 命令完成后输出 Web URL
- **WHEN** 用户执行 `mcp-test run --wait` 且有 failed cases
- **THEN** 完成后输出醒目的 Web URL 区域：
  ```
  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  🔗 View results in Testing Copilot:
     https://copilot.example.com/site/42/batch/BR-20260517-001
  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Failed cases — click to view details:
    ✗ Login validation     → https://copilot.example.com/site/42/testCase/108/run/RH-501
    ✗ Cart checkout flow   → https://copilot.example.com/site/42/testCase/215/run/RH-502
  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  ```

#### Scenario: results 命令显示 Web URL
- **WHEN** 用户执行 `mcp-test results <batchRunId>`
- **THEN** 每个 failed case 行末显示可点击 Web URL
- **AND** 末尾汇总区域显示 batch run 的 Web UI 总览 URL

#### Scenario: CI 环境中 URL 格式
- **WHEN** CLI 在 CI 环境中运行
- **THEN** Web URL 以 ANSI hyperlinks 格式输出（可点击）
- **AND** 同时输出纯文本 URL（兼容不支持 ANSI 的 CI 日志）

### Requirement: Wait-Mode Heartbeat (P0)
`--wait` 模式 SHALL 实现心跳保活机制，防止 CI 系统因长时间无日志输出而强制终止任务。

#### Scenario: 心跳输出
- **WHEN** 用户执行 `mcp-test run --wait` 且测试运行时间超过 60 秒
- **THEN** PollingEngine 每隔 60 秒输出一个心跳标记，保持 CI Job 活跃：
  ```
  [12/50] Running... 24 passed, 0 failed, 14 pending  (elapsed: 3m 42s)
  ```
- **AND** 心跳输出包含进度信息（已完成/总数、通过/失败/等待），不是无意义的 `.`

#### Scenario: Webhook 回调模式
- **WHEN** 用户使用 `--callback-url` 参数触发 `mcp-test run`（不带 `--wait`）
- **THEN** CLI 立即返回 BatchRunId 和 Web URL
- **AND** 测试完成后，平台主动 POST 结果到 callback URL
- **AND** CI/CD 模板中同时提供 `--wait` 和 `--callback-url` 两种模式示例

#### Scenario: 长时间运行警告
- **WHEN** 用户执行 `mcp-test run --wait` 且预估运行时间超过 `--timeout` 值
- **THEN** 在开始等待前输出警告：
  ```
  ⚠ Estimated run time may exceed timeout (600s). Consider using --callback-url for async mode.
  ```

### Requirement: `mcp-test open` Command (P1)
系统 SHALL 提供 `open` 命令，一键打开浏览器到 Web UI 详情页。支持本地、CI、WSL/远程三种环境。

#### Scenario: 本地环境打开浏览器
- **WHEN** 用户在本地桌面环境执行 `mcp-test open <batchRunId>`
- **THEN** 系统打开默认浏览器，导航到该 batch run 的 Web UI 页面

#### Scenario: CI 环境输出 URL
- **WHEN** 用户在 CI 环境中执行 `mcp-test open <batchRunId>`
- **THEN** 系统仅输出 URL 文本，不尝试打开浏览器

#### Scenario: WSL/远程环境回退
- **WHEN** 用户在 WSL 或远程 SSH 环境执行 `mcp-test open <batchRunId>`
- **AND** 浏览器启动失败（无 DISPLAY、无图形界面等）
- **THEN** 系统自动降级为 `--print` 模式，输出 URL 文本
- **AND** 输出提示："Cannot open browser. Copy this URL to view results:"

#### Scenario: open 指定 failed case
- **WHEN** 用户执行 `mcp-test open <batchRunId> --failed`
- **THEN** 系统打开浏览器到第一个 failed case 的 run history 详情页

#### Scenario: 显式 --print 模式
- **WHEN** 用户执行 `mcp-test open <batchRunId> --print`
- **THEN** 系统仅输出 URL，不尝试打开浏览器（适用于脚本集成）

### Requirement: Commit Association (P1)
系统 SHALL 在 CLI 触发的运行中自动附加 commit 信息，使 Web UI 能展示"哪个 commit 导致了失败"。

#### Scenario: CLI 自动采集 CI 上下文
- **WHEN** CLI 在 CI 环境中触发 `mcp-test run`
- **THEN** 请求自动附加 CI 上下文：commit SHA、branch、pipeline name、build number
- **AND** 这些信息存储在 BatchRunEntity 中
- **AND** Web UI 的 run history 详情页展示这些信息

#### Scenario: CI 环境变量映射
- **WHEN** CiDetector 在不同 CI 系统中运行
- **THEN** 按以下映射表采集上下文：

| CI System | Commit SHA | Branch | Build ID | Pipeline Name |
|-----------|-----------|--------|----------|---------------|
| GitHub Actions | `GITHUB_SHA` | `GITHUB_REF_NAME` | `GITHUB_RUN_ID` | `GITHUB_WORKFLOW` |
| GitLab CI | `CI_COMMIT_SHA` | `CI_COMMIT_BRANCH` | `CI_PIPELINE_ID` | `CI_PIPELINE_NAME` |
| Azure DevOps | `BUILD_SOURCEVERSION` | `BUILD_SOURCEBRANCHNAME` | `BUILD_BUILDID` | `BUILD_DEFINITIONNAME` |
| Jenkins | `GIT_COMMIT` | `BRANCH_NAME` | `BUILD_NUMBER` | `JOB_NAME` |

#### Scenario: Web UI 展示 commit 关联
- **WHEN** 用户在 Web UI 中查看 CLI 触发的 run history
- **THEN** 页面显示 commit SHA（可点击跳转到 Git 仓库）、branch 名称、pipeline 来源
- **AND** 历史运行列表中，每次运行关联对应的 commit

### Requirement: WebUrl Configuration (P1)
系统 SHALL 通过明确的配置项生成 Web UI URL，确保后端 API 能正确构建 deep link。

#### Scenario: WebUiBaseUrl 配置
- **WHEN** 后端需要生成 Web URL
- **THEN** URL 由 `appsettings.json` 中的 `WebUiBaseUrl` 配置项 + 路由规则拼接
- **AND** 路由规则：
  - Batch Run: `{WebUiBaseUrl}/site/{projectId}/batch/{batchRunId}`
  - Test Case Run: `{WebUiBaseUrl}/site/{projectId}/testCase/{testCaseId}/run/{runHistoryId}`
- **AND** `WebUiBaseUrl` 在 appsettings.json 中配置，如 `"WebUiBaseUrl": "https://copilot.company.com"`
- **AND** 如果 `WebUiBaseUrl` 未配置，`WebUrl` 字段返回 null，CLI 不输出 URL 区域

### Requirement: Enhanced Report with Deep Links (P1)
系统 SHALL 在报告中嵌入 Web UI deep link，实现报告到 Web UI 的无缝过渡。

#### Scenario: HTML 报告嵌入 deep link
- **WHEN** 用户执行 `mcp-test report <batchRunId> --format html --output report.html`
- **THEN** 生成的 HTML 报告中，每个 test case 名称可点击跳转到 Web UI
- **AND** 报告顶部显示醒目的 "🔍 Open in Testing Copilot" 按钮
- **AND** failed case 行有红色高亮和直接链接

#### Scenario: JUnit 报告嵌入 URL 属性
- **WHEN** 用户执行 `mcp-test report <batchRunId> --format junit --output junit.xml`
- **THEN** JUnit XML 的每个 `<testcase>` 元素包含 `url` 属性，指向 Web UI 详情页

### Requirement: Lightweight Failure Summary (P2)
`mcp-test analyze` 降级为轻量摘要，仅输出失败分类和 Web URL 引导，不做终端内深度分析。

#### Scenario: analyze 输出轻量摘要
- **WHEN** 用户执行 `mcp-test analyze <batchRunId>`
- **THEN** 系统输出简洁摘要：
  - 失败总数和分类（Environment / Functional / Timeout / Data）
  - 每个 module 的 pass/fail 概览
  - 醒目的 Web URL："👉 View detailed analysis in Testing Copilot: {url}"
- **AND** 不在终端内输出长篇分析报告

### Requirement: Web UI — CLI-Triggered Run Context (P1)
系统 SHALL 在 Web UI 中展示 CLI 触发的运行上下文，实现数据闭环。

#### Scenario: Web UI 标记 CLI 触发的运行
- **WHEN** 用户在 Web UI 中查看由 CLI 触发的 batch run
- **THEN** 运行记录显示 "CI/CD Triggered" 标记
- **AND** 显示触发来源（如 "Azure DevOps Pipeline #123"）、commit SHA、branch

#### Scenario: Web UI 展示完整 run history
- **WHEN** 开发收到 Web URL 并打开
- **THEN** 页面展示该次运行的完整 run history：每个 step 的执行详情、截图、变量值
- **AND** 如果 case 已 WriteBack，显示 WriteBack 状态标记
- **AND** 可查看原始步骤（Original Steps）

## MODIFIED Requirements

### Requirement: Enhanced CaseResult Model
`CaseResult` 模型新增以下字段：

- `WebUrl`: string — 指向 Web UI run history 详情页的完整 URL（依赖 `WebUiBaseUrl` 配置，未配置时为 null）
- `CommitSha`: string — 关联的 commit SHA
- `Branch`: string — 关联的 branch 名称
- `WriteBackStatus`: string — WriteBack 状态（"NotApplicable" / "Pending" / "Completed"）

### Requirement: Enhanced CliBatchResultModel
`CliBatchResultModel` 新增以下字段：

- `WebUrl`: string — 指向 Web UI batch run 总览页的完整 URL
- `ProjectId`: long — 项目 ID，用于构建 Web URL

### Requirement: Enhanced CliTriggerRunRequest
`CliTriggerRunRequest` 新增以下字段：

- `CiContext`: object — CI/CD 上下文信息（CommitSha, Branch, PipelineName, BuildNumber, Platform）

### Requirement: Enhanced PollingEngine
`PollingEngine` 新增心跳输出机制：

- 心跳间隔：60 秒
- 心跳格式：`[{finished}/{total}] {status}... {passed} passed, {failed} failed, {pending} pending (elapsed: {time})`
- 心跳输出到 stdout，确保 CI 系统不会因无日志而 kill

## REMOVED Requirements

### Requirement: AI-Powered Deep Analysis in Terminal
**Reason**: 调研显示 91% 用户首选在 Web UI 查看详情，65% 不希望在终端分析。终端内深度分析报告价值有限，analyze 命令降级为轻量摘要 + Web URL 引导。
**Migration**: `mcp-test analyze` 仍保留，但仅输出失败分类摘要和 Web URL，引导用户到 Web UI 查看详细分析。
