# MCP Test CLI & CI/CD 使用文档

## 目录
- [概述](#概述)
- [快速开始](#快速开始)
- [CLI安装和配置](#cli安装和配置)
- [CLI命令详解](#cli命令详解)
- [CI/CD集成](#cicd集成)
- [配置文件说明](#配置文件说明)
- [故障排查](#故障排查)

---

## 概述

MCP Test CLI 是一个命令行工具，用于与MCP Playwright测试平台集成，支持自动化测试执行、CI/CD流程集成和测试报告生成。

### 主要功能

- ✅ 用户认证和授权
- ✅ 项目和模块管理
- ✅ 测试套件执行
- ✅ 测试结果查看
- ✅ 报告生成（JUnit、Summary）
- ✅ CI/CD流水线集成
- ✅ 测试失败自动打开详情页

---

## 快速开始

### 环境要求

- .NET 8.0 SDK 或更高版本
- 支持的操作系统：Windows、Linux、macOS

### 最小配置示例

创建 `~/.mcp-test.yml` 配置文件：

```yaml
server: http://159.27.51.86:82
webUiBaseUrl: http://159.27.51.86:82
apiKey: your-api-key-here
project: OneForma
run:
  timeout: 600
  modules:
    - PMPAPC
    - UserAuth
ci:
  enabled: true
  blockPipeline: false
```

### 基本使用流程

```bash
# 1. 登录获取Token
mcp-test auth login http://159.27.51.86:82 intune 123456

# 2. 查看项目列表
mcp-test projects list

# 3. 运行测试
mcp-test run --project OneForma --modules PMPAPC --ci

# 4. 查看测试状态
mcp-test status <batchRunId>

# 5. 查看测试结果
mcp-test results <batchRunId>

# 6. 生成报告
mcp-test report <batchRunId> --format summary
```

---

## CLI安装和配置

### 安装方式

#### 1. 源码编译

```bash
# 克隆项目
git clone <repo-url>
cd MCPPlaywright/McpTest.Cli

# 编译项目
dotnet build -c Release

# 运行
dotnet bin/Release/net8.0/mcp-test.dll --help
```

#### 2. 使用预编译版本

下载最新的 `mcp-test` 可执行文件，添加到系统 PATH 中。

### 配置文件

CLI支持通过配置文件自动加载参数，避免每次命令都手动输入。

#### 配置文件路径

配置文件按以下优先级查找：
1. `./.mcp-test.yml` (当前目录)
2. `~/.mcp-test.yml` (用户主目录)
3. 环境变量

#### 配置文件格式

```yaml
# 服务器配置
server: http://159.27.51.86:82
# Web UI 基础 URL（前后端约定字段，与 appsettings.json 中的 WebUiBaseUrl 一致）
# 报告中跳转链接会使用此地址
webUiBaseUrl: http://159.27.51.86:82
apiKey: your-api-key-here
project: OneForma  # 项目ID或名称
environment: prod  # 可选，环境ID

# 运行配置
run:
  timeout: 600  # 超时时间（秒）
  headless: true
  modules:
    - PMPAPC
    - UserAuth
    - LoginModule
  suiteId: 123456789  # 可选，指定测试套件

# 报告配置
reporting:
  formats:
    - junit
    - summary
  artifactDir: ./test-results

# CI配置
ci:
  enabled: true
  provider: azure
  blockPipeline: false  # 是否在测试失败时阻塞流水线
  failThreshold: 0  # 允许失败的测试数量阈值
  uploadArtifacts: true
```

#### 环境变量

配置文件中的值可以通过环境变量覆盖：

```bash
# 环境变量格式：MCP_TEST_<配置名>
MCP_TEST_SERVER=http://159.27.51.86:82
# 登录接口地址（与 API 端口不同时使用，例如 Web 80 / API 82）
MCP_TEST_LOGIN_URL=http://159.27.51.86
# Web UI 基础地址（生成跳转链接时使用）
MCP_TEST_WEB_UI_BASE_URL=http://159.27.51.86:82
MCP_TEST_API_KEY=your-api-key
MCP_TEST_PROJECT=OneForma
MCP_TEST_ENVIRONMENT=prod
MCP_TEST_TIMEOUT=600
MCP_CI_ENABLED=true
```

---

## CLI命令详解

### 认证管理 (`auth`)

| 子命令 | 说明 |
|--------|------|
| `auth login <server> <username> <password>` | 使用用户名密码登录 |
| `auth login <server> <username> <password> --output-token` | 登录并仅输出Token（用于CI/CD） |
| `auth status` | 查看当前认证状态 |
| `auth logout` | 清除本地认证信息 |

#### 示例

```bash
# 登录
mcp-test auth login http://159.27.51.86:82 intune 123456

# 登录并获取Token（用于CI）
MCP_TEST_TOKEN=$(mcp-test auth login http://159.27.51.86:82 intune 123456 --output-token)

# 查看状态
mcp-test auth status

# 登出
mcp-test auth logout
```

### 项目管理 (`projects`)

| 命令 | 说明 |
|------|------|
| `projects list` | 列出所有可用项目 |

#### 示例

```bash
# 列出所有项目
mcp-test projects list
```

### 模块管理 (`modules`)

| 命令 | 说明 |
|------|------|
| `modules list --project <id/name>` | 列出指定项目下的所有测试模块 |

#### 示例

```bash
# 列出项目下的模块
mcp-test modules list --project OneForma
mcp-test modules list --project 852574161168793600
```

### 套件管理 (`suites`)

| 命令 | 说明 |
|------|------|
| `suites list --project <id/name>` | 列出指定项目下的所有测试套件 |

#### 示例

```bash
# 列出项目下的套件
mcp-test suites list --project OneForma
```

### 环境管理 (`environments`)

| 命令 | 说明 |
|------|------|
| `environments list --project <id>` | 列出指定项目下的所有测试环境 |

#### 示例

```bash
# 列出项目下的环境
mcp-test environments list --project 852574161168793600
```

### 测试运行 (`run`)

这是CLI的核心命令，用于触发和执行测试。

| 参数 | 必填 | 说明 |
|------|------|------|
| `--project <id/name>` | 是 | 项目ID或名称 |
| `--modules <mod1,mod2>` | 否 | 模块列表，逗号分隔 |
| `--suite <suiteId>` | 否 | 测试套件ID |
| `--testcases <case1,case2>` | 否 | 测试用例ID列表，逗号分隔 |
| `--environment <envId>` | 否 | 测试环境ID |
| `--wait` | 否 | 等待测试完成后再退出 |
| `--timeout <seconds>` | 否 | 超时时间（秒），默认600 |
| `--config <path>` | 否 | 指定配置文件路径 |
| `--headless` | 否 | 无头模式运行 |
| `--ci` | 否 | CI模式（启用无头模式、自动等待、生成报告） |

#### 示例

```bash
# 基本运行（使用配置文件）
mcp-test run

# 指定项目和模块
mcp-test run --project OneForma --modules PMPAPC,UserAuth

# 指定套件
mcp-test run --project OneForma --suite 979337950066122752

# CI模式（推荐在CI/CD中使用）
mcp-test run --project OneForma --modules PMPAPC --ci

# 等待测试完成
mcp-test run --project OneForma --modules PMPAPC --wait --timeout 300
```

#### 输出示例

```
Project resolved: OneForma (ID: 852574161168793600)
Triggering batch run...
Batch run started: BR-2024-06-03-0001
Waiting for batch run to complete (timeout: 600s)...
...................................

════════════════════════════════════════════════════════════════
                      BATCH RUN SUMMARY
════════════════════════════════════════════════════════════════

  Total: 15
  Passed: 12 (80%)
  Failed: 2
  Cancelled: 1
  Duration: 180s

  Status: ✗ Some failed

════════════════════════════════════════════════════════════════

  Breakdown by Module:
  - PMPAPC: 8 / 10 passed
  - UserAuth: 4 / 5 passed

════════════════════════════════════════════════════════════════
                      ❌ FAILED TEST CASES
════════════════════════════════════════════════════════════════

  [1] Login Test
      TestId: KR_LocalScanVoicePrompt_003
      Module: UserAuth
      Status: Failed
      Duration: 15s
      Error: Element not found
      View Details: http://159.27.51.86:82/suite/Detail/980461610881523712?suiteId=957267418101587968
      Open: mcp-test open http://159.27.51.86:82/suite/Detail/980461610881523712?suiteId=957267418101587968

  Total: 2 failed case(s)
════════════════════════════════════════════════════════════════

════════════════════════════════════════════════════════════════
                      🔧 TROUBLESHOOTING GUIDE
════════════════════════════════════════════════════════════════

  To investigate failures:
  ├─ View detailed report: mcp-test report BR-2024-06-03-0001 --format summary
  ├─ Open batch run in browser: mcp-test open http://159.27.51.86:82/BatchRun/Detail/BR-2024-06-03-0001
  ├─ Get full results: mcp-test results BR-2024-06-03-0001
  └─ Check status: mcp-test status BR-2024-06-03-0001

  Common issues and fixes:
  • Timeout errors: Increase --timeout value
  • Authentication issues: Re-run 'mcp-test auth login'
  • Network errors: Check server connectivity
  • Test failures: Review test case definitions in the portal
════════════════════════════════════════════════════════════════
```

### 状态查询 (`status`)

| 参数 | 必填 | 说明 |
|------|------|------|
| `<batchRunId>` | 是 | 批次运行ID |

#### 示例

```bash
# 查看测试运行状态
mcp-test status BR-2024-06-03-0001
```

### 结果查询 (`results`)

| 参数 | 必填 | 说明 |
|------|------|------|
| `<batchRunId>` | 是 | 批次运行ID |

#### 示例

```bash
# 获取测试详细结果
mcp-test results BR-2024-06-03-0001
```

### 报告生成 (`report`)

| 参数 | 必填 | 说明 |
|------|------|------|
| `<batchRunId>` | 是 | 批次运行ID |
| `--format <junit/summary>` | 否 | 报告格式，默认 summary |
| `--output <path>` | 否 | 输出文件路径 |

#### 支持的报告格式

| 格式 | 说明 |
|------|------|
| `summary` | JSON格式的汇总报告，包含模块统计、失败用例详情 |
| `junit` | JUnit XML格式，用于CI/CD流水线的测试结果发布 |

#### 示例

```bash
# 生成汇总报告
mcp-test report BR-2024-06-03-0001 --format summary

# 生成JUnit报告并保存到指定路径
mcp-test report BR-2024-06-03-0001 --format junit --output ./reports/test-results.xml
```

#### JUnit报告示例

```xml
<?xml version="1.0" encoding="utf-8"?>
<testsuites name="MCP Test Batch Run BR-2024-06-03-0001" tests="15" failures="2" errors="0" skipped="1" time="180" timestamp="2024-06-03T10:30:00">
  <testsuite name="__SUMMARY__" tests="15" failures="2" errors="0" skipped="1" time="180">
    <properties>
      <property name="BatchRunId" value="BR-2024-06-03-0001" />
      <property name="ProjectId" value="852574161168793600" />
      <property name="Status" value="Completed" />
      <property name="WebUrl" value="http://159.27.51.86:82/BatchRun/Detail/BR-2024-06-03-0001" />
      <property name="TotalTests" value="15" />
      <property name="Passed" value="12" />
      <property name="Failed" value="2" />
      <property name="Cancelled" value="1" />
      <property name="PassRate" value="80" />
      <property name="TotalDurationSeconds" value="180" />
      <property name="GeneratedAt" value="2024-06-03 10:33:00" />
    </properties>
  </testsuite>
  <testsuite name="PMPAPC" tests="10" failures="1" errors="0" skipped="0" time="120">
    <properties>
      <property name="Module" value="PMPAPC" />
      <property name="Passed" value="9" />
      <property name="Failed" value="1" />
      <property name="PassRate" value="90" />
    </properties>
    <testcase name="KR_LocalScanVoicePrompt_002 - Step 1" classname="PMPAPC" time="15" status="Success" testId="KR_LocalScanVoicePrompt_002" module="PMPAPC" />
    <testcase name="KR_LocalScanVoicePrompt_003 - Step 1" classname="PMPAPC" time="15" status="Failed" testId="KR_LocalScanVoicePrompt_003" module="PMPAPC">
      <failure message="Element not found" type="AssertionError">Element not found</failure>
      <properties>
        <property name="TestCaseId" value="980461610881523712" />
        <property name="TestName" value="Login Test" />
        <property name="Module" value="PMPAPC" />
        <property name="SuiteId" value="957267418101587968" />
        <property name="StartRunTime" value="2024-06-03 10:30:15" />
        <property name="EndRunTime" value="2024-06-03 10:30:30" />
      </properties>
    </testcase>
  </testsuite>
  <testsuite name="UserAuth" tests="5" failures="1" errors="0" skipped="1" time="60">
    <!-- ... -->
  </testsuite>
</testsuites>
```

### 打开链接 (`open`)

| 参数 | 必填 | 说明 |
|------|------|------|
| `<url>` | 是 | 要在浏览器中打开的URL |

#### 示例

```bash
# 在浏览器中打开测试详情页
mcp-test open http://159.27.51.86:82/suite/Detail/980461610881523712?suiteId=957267418101587968
```

### 命令列表 (`commands`)

列出所有可用命令及其说明。

#### 示例

```bash
# 查看所有命令
mcp-test commands
```

### 配置管理 (`config`)

| 子命令 | 说明 |
|--------|------|
| `config init [path]` | 初始化配置文件 |
| `config show` | 显示当前配置 |

#### 示例

```bash
# 初始化配置文件
mcp-test config init .mcp-test.yml

# 显示当前配置
mcp-test config show
```

### 取消运行 (`cancel`)

| 参数 | 必填 | 说明 |
|------|------|------|
| `<batchRunId>` | 是 | 批次运行ID |
| `--force` | 否 | 强制取消，跳过确认 |

#### 示例

```bash
# 取消测试运行
mcp-test cancel BR-2024-06-03-0001

# 强制取消（不确认）
mcp-test cancel BR-2024-06-03-0001 --force
```

---

## CI/CD集成

### Azure DevOps Pipeline

#### 完整的Pipeline配置

```yaml
trigger:
  - main
  - develop
  - feature/*

pool:
  vmImage: 'ubuntu-latest'

variables:
  MCP_TEST_SERVER: 'http://159.27.51.86:82'
  MCP_TEST_LOGIN_URL: 'http://159.27.51.86'
  MCP_TEST_WEB_UI_BASE_URL: 'http://159.27.51.86:82'
  MCP_TEST_PROJECT: 'OneForma'
  MCP_TEST_MODULES: 'PMPAPC,UserAuth'
  MCP_TEST_TIMEOUT: '600'
  MCP_CI_ENABLED: 'true'

stages:
- stage: Build
  displayName: 'Build CLI'
  jobs:
  - job: Build
    displayName: 'Build CLI Tool'
    steps:
    - checkout: self
    - task: UseDotNet@2
      displayName: 'Use .NET 8.0'
      inputs:
        packageType: sdk
        version: '8.0.x'
        installationPath: $(Agent.ToolsDirectory)/dotnet
    
    - task: DotNetCoreCLI@2
      displayName: 'Build CLI'
      inputs:
        command: build
        projects: 'McpTest.Cli/McpTest.Cli.csproj'
        arguments: '--configuration Release'
    
    - task: DotNetCoreCLI@2
      displayName: 'Publish CLI'
      inputs:
        command: publish
        projects: 'McpTest.Cli/McpTest.Cli.csproj'
        publishWebProjects: false
        arguments: '--configuration Release --output $(Build.ArtifactStagingDirectory)/cli'
    
    - publish: '$(Build.ArtifactStagingDirectory)/cli'
      artifact: cli

- stage: RunTests
  displayName: 'Run MCP Tests'
  dependsOn: Build
  jobs:
  - job: RunTests
    displayName: 'Execute Test Suite'
    steps:
    - checkout: none
    - download: current
      artifact: cli
    
    - task: UseDotNet@2
      displayName: 'Use .NET 8.0'
      inputs:
        packageType: runtime
        version: '8.0.x'
    
    - bash: |
        # 登录并获取Token
        echo "=== Authenticating ==="
        MCP_TEST_TOKEN=$(dotnet $(Pipeline.Workspace)/cli/mcp-test.dll auth login "$(MCP_TEST_SERVER)" "$(MCP_TEST_USERNAME)" "$(MCP_TEST_PASSWORD)" --output-token)
        echo "MCP_TEST_TOKEN is set: $(if [ -n "$MCP_TEST_TOKEN" ]; then echo "Yes"; else echo "No"; fi)"
        
        # 导出环境变量
        echo "export MCP_TEST_TOKEN=$MCP_TEST_TOKEN" > set-env.sh
        echo "export MCP_TEST_SERVER=$(MCP_TEST_SERVER)" >> set-env.sh
        echo "export MCP_TEST_PROJECT=$(MCP_TEST_PROJECT)" >> set-env.sh
        echo "export MCP_TEST_TIMEOUT=$(MCP_TEST_TIMEOUT)" >> set-env.sh
        echo "export MCP_CI_ENABLED=$(MCP_CI_ENABLED)" >> set-env.sh
        echo "export MCP_CI_BLOCKPIPELINE=false" >> set-env.sh
      displayName: 'Step 1: Authenticate'
      env:
        MCP_TEST_USERNAME: $(MCP_TEST_USERNAME)
        MCP_TEST_PASSWORD: $(MCP_TEST_PASSWORD)
    
    - bash: |
        # 加载环境变量
        source set-env.sh
        
        # 创建报告目录
        mkdir -p $(Pipeline.Workspace)/test-results
        
        # 运行测试
        echo "=== Running Tests ==="
        echo "Server: $MCP_TEST_SERVER"
        echo "Project: $MCP_TEST_PROJECT"
        echo "Modules: $(MCP_TEST_MODULES)"
        echo "Timeout: $MCP_TEST_TIMEOUT seconds"
        
        dotnet $(Pipeline.Workspace)/cli/mcp-test.dll run \
          --project "$MCP_TEST_PROJECT" \
          --modules "$(MCP_TEST_MODULES)" \
          --timeout "$MCP_TEST_TIMEOUT" \
          --ci
        
        TEST_EXIT_CODE=$?
        echo "Test exit code: $TEST_EXIT_CODE"
        exit $TEST_EXIT_CODE
      displayName: 'Step 2: Run Tests'
      env:
        MCP_TEST_TOKEN: $(MCP_TEST_TOKEN)
      continueOnError: false
    
    - task: PublishTestResults@2
      displayName: 'Publish JUnit Results'
      condition: succeededOrFailed()
      inputs:
        testResultsFormat: 'JUnit'
        testResultsFiles: '**/test-report-*.xml'
        searchFolder: '$(Pipeline.Workspace)/test-results'
        failIfNoTests: false
        failTaskOnFailedTests: false
        mergeTestResults: true
        testRunTitle: 'MCP Test Run'
    
    - publish: '$(Pipeline.Workspace)/test-results'
      artifact: test-results
      condition: succeededOrFailed()
      displayName: 'Upload Test Results'
```

#### Pipeline变量配置

在Azure DevOps项目设置中配置以下变量：

| 变量名 | 说明 | 示例值 |
|--------|------|--------|
| `MCP_TEST_SERVER` | API 服务器地址 | `http://159.27.51.86:82` |
| `MCP_TEST_LOGIN_URL` | 登录接口地址（可选，与 API 端口不同时使用） | `http://159.27.51.86` |
| `MCP_TEST_WEB_UI_BASE_URL` | Web UI 基础地址（生成跳转链接时使用） | `http://159.27.51.86:82` |
| `MCP_TEST_USERNAME` | 登录用户名 | `intune` |
| `MCP_TEST_PASSWORD` | 登录密码（设为秘密变量） | `********` |
| `MCP_TEST_PROJECT` | 默认项目ID或名称 | `OneForma` |
| `MCP_TEST_MODULES` | 测试模块列表，逗号分隔 | `PMPAPC,UserAuth` |
| `MCP_TEST_TIMEOUT` | 超时时间（秒） | `600` |
| `MCP_CI_ENABLED` | 是否启用CI模式 | `true` |

#### 关键Pipeline配置说明

1. **测试失败不阻塞**：设置 `failTaskOnFailedTests: false` 确保即使测试失败，Pipeline也能继续执行

2. **条件发布**：使用 `condition: succeededOrFailed()` 确保无论测试成功还是失败，都会发布测试结果

3. **Token传递**：使用环境变量 `MCP_TEST_TOKEN` 在步骤间传递认证信息

4. **报告生成**：CLI在CI模式下会自动生成JUnit和Summary格式的报告

5. **失败重试**：可以在Pipeline中添加重试机制，处理临时性失败

---

## 配置文件说明

### 完整配置示例

```yaml
# 服务器配置
server: http://159.27.51.86:82
webUiBaseUrl: http://159.27.51.86:82
apiKey: 1234567890abcdefghijklmnopqrstuvwx
project: OneForma
environment: prod

# 运行配置
run:
  timeout: 600
  headless: true
  modules:
    - PMPAPC
    - UserAuth
    - LoginModule
  suiteId: null
  callbackUrl: https://webhook.example.com/test-complete

# 报告配置
reporting:
  formats:
    - junit
    - summary
  artifactDir: ./test-results

# CI配置
ci:
  enabled: true
  provider: azure
  blockPipeline: false
  failThreshold: 0
  uploadArtifacts: true

# 日志配置
logging:
  level: info
  file: ./logs/mcp-test.log
```

### 配置选项详解

#### 服务器配置

| 配置项 | 类型 | 必需 | 默认值 | 说明 |
|--------|------|------|--------|------|
| `server` | 字符串 | 是 | - | 测试平台API地址 |
| `apiKey` | 字符串 | 是 | - | 认证Token（通过 `auth login` 获取） |
| `project` | 字符串/数字 | 否 | - | 默认项目ID或名称 |
| `environment` | 数字 | 否 | - | 默认环境ID |

#### 运行配置

| 配置项 | 类型 | 必需 | 默认值 | 说明 |
|--------|------|------|--------|------|
| `timeout` | 数字 | 否 | 600 | 测试超时时间（秒） |
| `headless` | 布尔 | 否 | false | 是否以无头模式运行 |
| `modules` | 数组 | 否 | - | 默认测试模块列表 |
| `suiteId` | 数字 | 否 | - | 默认测试套件ID |
| `callbackUrl` | 字符串 | 否 | - | 测试完成后的回调URL |

#### 报告配置

| 配置项 | 类型 | 必需 | 默认值 | 说明 |
|--------|------|------|--------|------|
| `formats` | 数组 | 否 | ['junit', 'summary'] | 报告格式列表 |
| `artifactDir` | 字符串 | 否 | './test-results' | 报告输出目录 |

#### CI配置

| 配置项 | 类型 | 必需 | 默认值 | 说明 |
|--------|------|------|--------|------|
| `enabled` | 布尔 | 否 | false | 是否启用CI模式 |
| `provider` | 字符串 | 否 | 'azure' | CI/CD提供商 |
| `blockPipeline` | 布尔 | 否 | false | 测试失败时是否阻塞流水线 |
| `failThreshold` | 数字 | 否 | 0 | 允许失败的测试数量阈值 |
| `uploadArtifacts` | 布尔 | 否 | true | 是否上传构建产物 |

---

## 故障排查

### 常见问题

#### 1. 认证问题

**错误信息**：
```
Error: Not logged in or login expired
```

**解决方案**：
```bash
# 重新登录
mcp-test auth login http://159.27.51.86:82 intune 123456

# 检查认证状态
mcp-test auth status
```

#### 2. 项目找不到

**错误信息**：
```
Project 'MyProject' not found. Available projects:
  - OneForma (ID: 852574161168793600)
  - AnotherProject (ID: 1234567890)
```

**解决方案**：
```bash
# 查看可用项目列表
mcp-test projects list

# 使用正确的项目名称或ID
mcp-test run --project OneForma --modules PMPAPC
```

#### 3. 超时错误

**错误信息**：
```
Error: Timeout waiting for batch run to complete
```

**解决方案**：
```bash
# 增加超时时间
mcp-test run --project OneForma --modules PMPAPC --timeout 1200
```

#### 4. 模块找不到

**错误信息**：
```
Module 'PMPAPC' not found
```

**解决方案**：
```bash
# 查看项目下的可用模块
mcp-test modules list --project OneForma
```

#### 5. Token非ASCII字符问题

**错误信息**：
```
Error: Request headers must contain only ASCII characters
```

**解决方案**：确保使用 `--output-token` 选项获取纯Token：
```bash
MCP_TEST_TOKEN=$(mcp-test auth login http://159.27.51.86:82 intune 123456 --output-token)
```

### 调试模式

使用环境变量启用调试输出：

```bash
# Windows
set MCP_TEST_DEBUG=true
mcp-test run --project OneForma

# Linux/macOS
export MCP_TEST_DEBUG=true
mcp-test run --project OneForma
```

### 诊断命令

```bash
# 显示当前配置
mcp-test config show

# 检查认证状态
mcp-test auth status

# 查看项目列表
mcp-test projects list

# 查看模块列表
mcp-test modules list --project OneForma

# 查看套件列表
mcp-test suites list --project OneForma
```

### 日志文件

CLI日志默认输出到控制台。可以在配置文件中指定日志文件：

```yaml
logging:
  file: ./logs/mcp-test.log
  level: debug
```

---

## 高级用法

### 1. 自定义报告解析

JUnit报告可以被大多数CI/CD平台解析，可以在报告生成后添加自定义处理：

```bash
# 生成JUnit报告
mcp-test report BR-2024-06-03-0001 --format junit --output test-results.xml

# 使用脚本解析报告
python parse-junit.py test-results.xml
```

### 2. 批量处理多个项目

```bash
# projects.txt
OneForma
ProjectA
ProjectB

# 批量运行脚本
while read project; do
  echo "Running tests for $project"
  mcp-test run --project "$project" --modules PMPAPC --ci
done < projects.txt
```

### 3. Webhook集成

配置 `callbackUrl` 接收测试完成通知：

```yaml
run:
  callbackUrl: https://webhook.example.com/test-complete
```

### 4. 多环境测试

```bash
# 测试开发环境
mcp-test run --project OneForma --modules PMPAPC --environment dev

# 测试生产环境
mcp-test run --project OneForma --modules PMPAPC --environment prod
```

---

## 最佳实践

### 1. 配置文件管理

- 将 `.mcp-test.yml` 添加到项目仓库
- 使用环境变量覆盖敏感信息（如 `apiKey`）
- 为不同环境准备不同的配置文件（`.mcp-test.dev.yml`、`.mcp-test.prod.yml`）

### 2. CI/CD流水线优化

- 设置合理的超时时间（根据实际测试执行时间）
- 使用 `--ci` 参数简化CI配置
- 测试失败时不阻塞流水线（`blockPipeline: false`）
- 总是发布测试结果，方便分析失败原因

### 3. 测试组织

- 使用模块组织测试用例
- 为不同的业务场景创建测试套件
- 合理设置测试执行顺序和依赖关系

### 4. 监控和告警

- 配置测试失败告警
- 监控测试成功率趋势
- 定期检查测试执行时间，识别性能问题

---

## 附录

### A. 退出码说明

| 退出码 | 说明 |
|--------|------|
| 0 | 成功 |
| 1 | 通用错误 |
| 2 | 无效参数 |
| 3 | 未认证 |
| 4 | 测试失败 |
| 130 | 用户中断（Ctrl+C） |

### B. 错误信息速查表

| 错误信息 | 原因 | 解决方案 |
|----------|------|----------|
| `Not logged in or login expired` | Token无效或过期 | 重新登录 |
| `Project not found` | 项目ID/名称错误 | 使用正确的项目ID/名称 |
| `Module not found` | 模块名称错误 | 查看可用模块列表 |
| `Timeout waiting for batch run` | 测试超时 | 增加超时时间 |
| `Request headers must contain only ASCII` | Token包含非ASCII字符 | 使用 `--output-token` 获取纯Token |
| `Invalid URL` | 服务器地址格式错误 | 检查服务器地址 |
| `Connection refused` | 网络连接失败 | 检查网络连接和服务器状态 |

### C. 相关链接

- Web平台：http://159.27.51.86:82
- API文档：http://159.27.51.86:82/swagger
- 项目仓库：<repo-url>
- 问题反馈：<issue-url>

---

## 更新日志

### v1.0.0 (2024-06-03)

- ✅ 初始版本发布
- ✅ 支持用户认证
- ✅ 支持测试运行和监控
- ✅ 支持JUnit和Summary报告
- ✅ 支持CI/CD集成
- ✅ 支持项目名称解析
- ✅ 支持测试失败链接跳转
- ✅ 默认关闭Pipeline阻塞功能
