# MCP Test CLI - Azure DevOps 演示指南

## 🚀 演示概述

本演示展示如何将 MCP Test CLI 集成到 Azure DevOps CI/CD 流水线中，实现代码推送时自动触发测试。

---

## 📋 演示环境

| 项目 | 值 |
|------|-----|
| **MCP Test Server** | `http://159.27.51.86:85/` |
| **API Key** | `5b1ac33272d84e7fb5aea18c26a858a0` |
| **Azure DevOps** | `https://pactera1us.visualstudio.com/CN_Digital/_build` |
| **CLI Version** | `v1.0.0` |

---

## 🎯 演示步骤

### Step 1: 运行演示脚本

```bash
cd "d:\Code\AI Testing\MCPPlaywright"
.\demo.bat
```

### Step 2: 展示 CLI 功能

| 命令 | 功能描述 |
|------|----------|
| `mcp-test auth login <server> <api-key>` | 登录认证 |
| `mcp-test auth status` | 查看认证状态 |
| `mcp-test projects list` | 列出项目 |
| `mcp-test modules list --project <id>` | 列出模块 |
| `mcp-test run --project <id> --wait` | 触发测试运行 |
| `mcp-test status <batchRunId>` | 查看运行状态 |
| `mcp-test results <batchRunId>` | 查看测试结果 |
| `mcp-test report <batchRunId>` | 生成 JUnit 报告 |

### Step 3: 配置 Azure DevOps Pipeline

1. **登录 Azure DevOps**
   - 访问: https://pactera1us.visualstudio.com/CN_Digital/_build

2. **添加秘密变量**
   - 进入 **Library** → **Variable groups**
   - 创建变量组 `MCP-Test-Variables`
   - 添加变量:
     - `MCP_TEST_SERVER`: `http://159.27.51.86:85/`
     - `MCP_TEST_API_KEY`: `5b1ac33272d84e7fb5aea18c26a858a0`

3. **创建 Pipeline**
   - 进入 **Pipelines** → **New pipeline**
   - 选择代码仓库
   - 选择 **Existing Azure Pipelines YAML file**
   - 指定路径: `azure-pipelines.yml`

---

## 🔧 核心配置文件

### azure-pipelines.yml

```yaml
# 触发条件
trigger:
- main
- develop

pr:
- main

pool:
  vmImage: 'ubuntu-latest'

variables:
  MCP_TEST_SERVER: $(MCP_TEST_SERVER)
  MCP_TEST_API_KEY: $(MCP_TEST_API_KEY)

stages:
- stage: Setup
  jobs:
  - job: Setup
    steps:
    - task: UseDotNet@2
      inputs:
        packageType: 'sdk'
        version: '8.0.x'
    - task: DotNetCoreCLI@2
      inputs:
        command: 'custom'
        custom: 'tool'
        arguments: 'install -g McpTest.Cli --version 1.0.0'

- stage: RunTests
  jobs:
  - job: RunTests
    steps:
    - script: |
        mcp-test auth login $(MCP_TEST_SERVER) $(MCP_TEST_API_KEY)
        mcp-test run --project 1 --modules UserAuth,ShoppingCart --wait
        mcp-test report BR-LATEST --format junit --output reports/junit.xml
      env:
        MCP_TEST_SERVER: $(MCP_TEST_SERVER)
        MCP_TEST_API_KEY: $(MCP_TEST_API_KEY)

- stage: Publish
  jobs:
  - job: Publish
    steps:
    - task: PublishBuildArtifacts@1
      inputs:
        PathtoPublish: 'reports'
        ArtifactName: 'test-reports'
    - task: PublishTestResults@2
      inputs:
        testResultsFormat: 'JUnit'
        testResultsFiles: 'reports/junit.xml'
```

---

## 📊 预期演示效果

### 1. CLI 认证成功
```
✓ Authenticated successfully.
  Server: http://159.27.51.86:85
  Credentials saved to ~/.mcp-test/config.yml
```

### 2. 项目列表
```
ID                     Name                   Description
─────────────────────────────────────────────────────────────────
1                      E-Commerce Platform    Main e-commerce web application
2                      Admin Portal           Internal management dashboard
```

### 3. 测试运行进度
```
Waiting for batch run to complete...
[5s]  [███░░░░░░░░░░░░░░░░░] 8/51 (15%) Running...
[35s] [██████████████████░░] 47/51 (92%) Running...
[42s] [████████████████████] 51/51 (100%) Finished...

Batch run completed: 44 passed, 6 failed
```

### 4. JUnit 报告生成
```
JUnit report saved to: reports/junit.xml
```

---

## ⚙️ 本地测试命令

```bash
# 进入 CLI 目录
cd "d:\Code\AI Testing\MCPPlaywright\McpTest.Cli"

# 登录认证
dotnet run -- auth login http://159.27.51.86:85/ 5b1ac33272d84e7fb5aea18c26a858a0

# 查看认证状态
dotnet run -- auth status

# 演示模式运行完整流程
dotnet run -- demo full

# 单独演示某个功能
dotnet run -- demo auth
dotnet run -- demo run
dotnet run -- demo report
```

---

## 📝 Azure DevOps 集成清单

- [ ] 在 Azure DevOps Library 中配置秘密变量
- [ ] 创建 Pipeline 使用 azure-pipelines.yml
- [ ] 配置变量组 `MCP-Test-Variables`
- [ ] 测试 Pipeline 运行
- [ ] 查看测试报告和结果

---

## ❓ 常见问题

**Q: 如何处理网络代理问题？**
A: 在 Azure DevOps 中配置代理环境变量，或使用不受代理影响的网络环境。

**Q: 测试超时怎么办？**
A: 在 `azure-pipelines.yml` 中增加 `timeoutInMinutes` 参数，或调整 CLI 的 `--timeout` 参数。

**Q: 如何自定义测试模块？**
A: 修改 `azure-pipelines.yml` 中的 `--modules` 参数，如 `--modules UserAuth,ShoppingCart,Checkout`。

---

## 📞 技术支持

如有问题，请联系 MCP Test 团队。
