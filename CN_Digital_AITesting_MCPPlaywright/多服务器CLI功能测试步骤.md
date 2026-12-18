# 多服务器 CLI 功能测试步骤文档

> **测试日期**: 2026-07-04 | **测试人员**: ___ | **CLI 版本**: Release build (2026-07-04)
>
> **测试目标**: 验证 MCP Test CLI 三大核心需求（多项目配置、CLI 命令增强、CI/CD 集成）的功能正确性

---

## 〇、测试环境准备

### 0.1 确认 CLI 已构建

```powershell
# 确认 DLL 存在
Test-Path "d:\Code\AI Testing\MCPPlaywright\McpTest.Cli\bin\Release\net8.0\mcp-test.dll"
# 应输出: True
```

### 0.2 设置 CLI 别名（简化后续命令）

```powershell
# 在测试用的 PowerShell 窗口中执行
$CLI = "d:\Code\AI Testing\MCPPlaywright\McpTest.Cli\bin\Release\net8.0\mcp-test.dll"
# 后续所有命令用 dotnet $CLI <args> 调用
# 例如: dotnet $CLI --version
```

### 0.3 备份当前配置

```powershell
# 备份项目级配置
Copy-Item ".mcp-test.yml" ".mcp-test.yml.bak" -Force

# 备份用户级配置（如果存在）
$userConfig = "$env:USERPROFILE\.mcp-test\config.yml"
if (Test-Path $userConfig) { Copy-Item $userConfig "$userConfig.bak" -Force }

# 备份凭证文件（如果存在）
$credFile = "$env:USERPROFILE\.mcp-test\credentials.json"
if (Test-Path $credFile) { Copy-Item $credFile "$credFile.bak" -Force }
```

### 0.4 测试服务器信息

| 项 | 值 |
|---|---|
| 服务器地址 | `http://143.64.213.113` |
| 用户名 | `admin` |
| 密码 | `123456` |
| 默认 API Key | `5b1ac33272d84e7fb5aea18c26a858a0` |
| 默认项目 ID | `1` |

---

## 一、测试一：多项目配置与集中管理

### 1.1 向后兼容测试（旧单服务器配置自动迁移）

**前置条件**: 使用项目根目录现有的 `.mcp-test.yml`（旧格式，仅 `server:` 字段）

**步骤**:

```powershell
# 步骤 1: 确认当前配置是旧格式（应有 server/api_key/project 字段，无 servers 字段）
Get-Content ".mcp-test.yml"

# 步骤 2: 执行 config show，验证旧配置能正常加载
dotnet $CLI config show

# 步骤 3: 执行 servers list，验证旧配置自动迁移为 default-server
dotnet $CLI servers list
```

**预期结果**:
- 步骤 2: 输出当前配置信息（Server、Project、ApiKey 等），无报错
- 步骤 3: 列表中显示 1 个服务器 `default-server`，URL 为 `http://143.64.213.113`，Current 列显示 `✓`

**验证点**: 旧配置文件未被修改（迁移仅在内存中进行）

```powershell
# 确认配置文件未被写入新格式
Get-Content ".mcp-test.yml" | Select-String "servers"
# 应无输出（文件中仍无 servers 字段）
```

### 1.2 多服务器配置测试（场景二：异源部署）

**步骤**:

```powershell
# 步骤 1: 添加第一个服务器（复用现有地址）
dotnet $CLI servers add --id prod-server --name "生产环境" --url "http://143.64.213.113" --description "主生产服务器"

# 步骤 2: 添加第二个服务器（用同一地址模拟异源部署，便于测试）
dotnet $CLI servers add --id test-server --name "测试环境" --url "http://143.64.213.113" --description "测试服务器"

# 步骤 3: 列出所有服务器
dotnet $CLI servers list
```

**预期结果**:
- 步骤 1: 输出 `✓ Server added: 生产环境 (prod-server)`，并提示下一步 login/select 命令
- 步骤 2: 输出 `✓ Server added: 测试环境 (test-server)`
- 步骤 3: 列出 2 个服务器（prod-server、test-server），其中 default-server 可能也仍存在

### 1.3 服务器详情查看

```powershell
dotnet $CLI servers show prod-server
```

**预期结果**:
- 显示 Server ID、Name、URL、Description
- `API Key set:` 显示 `False`（尚未配置 apiKey）
- `Token stored:` 显示 `False`（尚未登录）
- Projects 列表为空（未配置 projects）

### 1.4 服务器登录认证（多服务器凭证隔离）

```powershell
# 步骤 1: 对 prod-server 登录
dotnet $CLI servers login prod-server admin 123456

# 步骤 2: 对 test-server 登录
dotnet $CLI servers login test-server admin 123456

# 步骤 3: 再次查看 prod-server 详情
dotnet $CLI servers show prod-server

# 步骤 4: 查看凭证文件
Get-Content "$env:USERPROFILE\.mcp-test\credentials.json"
```

**预期结果**:
- 步骤 1: 输出 `✓ Authenticated successfully.`，Token saved to credentials store
- 步骤 2: 同上
- 步骤 3: `Token stored:` 显示 `True`
- 步骤 4: JSON 文件中包含两个 serverId 的 token 条目

### 1.5 当前上下文切换

```powershell
# 步骤 1: 切换到 prod-server
dotnet $CLI servers select prod-server

# 步骤 2: 列出服务器，确认 Current 标记
dotnet $CLI servers list

# 步骤 3: 切换到 test-server
dotnet $CLI servers select test-server

# 步骤 4: 再次列出，确认 Current 标记变化
dotnet $CLI servers list
```

**预期结果**:
- 步骤 1: 输出 `✓ Current server set to: 测试环境 (prod-server)`
- 步骤 2: prod-server 行的 Current 列显示 `✓`
- 步骤 4: test-server 行的 Current 列显示 `✓`

### 1.6 服务器删除

```powershell
# 步骤 1: 删除 test-server
dotnet $CLI servers remove test-server

# 步骤 2: 列出服务器
dotnet $CLI servers list

# 步骤 3: 确认凭证文件中 test-server 的 token 已清除
Get-Content "$env:USERPROFILE\.mcp-test\credentials.json"
```

**预期结果**:
- 步骤 1: 输出 `✓ Server removed: test-server`
- 步骤 2: 列表中不再有 test-server
- 步骤 3: credentials.json 中不再有 test-server 条目

### 1.7 环境变量覆盖测试

```powershell
# 步骤 1: 通过环境变量覆盖当前服务器
$env:MCP_TEST_CURRENT_SERVER = "prod-server"
$env:MCP_TEST_CURRENT_PROJECT = "1"

# 步骤 2: 执行 servers list 验证环境变量未影响配置文件
dotnet $CLI servers list

# 步骤 3: 执行 run --ci（应使用环境变量指定的服务器）
dotnet $CLI run --ci --timeout 60

# 步骤 4: 清理环境变量
Remove-Item Env:\MCP_TEST_CURRENT_SERVER
Remove-Item Env:\MCP_TEST_CURRENT_PROJECT
```

**预期结果**:
- 步骤 3: 命令使用 prod-server 执行测试，正常触发并轮询状态

---

## 二、测试二：CLI 命令增强（第一阶段）

### 2.1 `--server` 参数测试（指定服务器执行）

**前置条件**: 已完成 1.2-1.4（存在 2 个服务器并已登录）

```powershell
# 步骤 1: 用 prod-server 查询项目列表
dotnet $CLI projects list --server prod-server

# 步骤 2: 用 prod-server 查询模块
dotnet $CLI modules list --project 1 --server prod-server

# 步骤 3: 用 prod-server 查询套件
dotnet $CLI suites list --project 1 --server prod-server

# 步骤 4: 用 prod-server 查询环境
dotnet $CLI environments list --project 1 --server prod-server
```

**预期结果**:
- 所有命令正常返回数据，无 `Server not found` 或认证错误

### 2.2 不存在的服务器参数测试（负向测试）

```powershell
# 用不存在的服务器 ID 查询
dotnet $CLI projects list --server non-existent-server
```

**预期结果**:
- 输出错误: `✗ Error: Server 'non-existent-server' not found. Run 'mcp-test servers list' to see available servers.`
- 退出码非 0

### 2.3 `run --server` 单服务器执行

```powershell
# 指定服务器执行测试（不等待完成，仅触发）
dotnet $CLI run --project 1 --server prod-server --timeout 60
```

**预期结果**:
- 显示 `Triggering batch test run...`
- 输出 `✓ Batch run triggered successfully.` 及 BatchRunId
- 提示 `Track progress: mcp-test status <batchRunId>`

### 2.4 `run --all-servers` 跨服务器批量执行

**前置条件**: 配置 2 个服务器（如 1.2 步骤所做），并都已完成登录

```powershell
# 重新添加 test-server（如已删除）
dotnet $CLI servers add --id test-server --name "测试环境" --url "http://143.64.213.113"
dotnet $CLI servers login test-server admin 123456

# 步骤 1: 对所有服务器执行测试（CI 模式，会等待完成）
dotnet $CLI run --all-servers --ci --timeout 120
```

**预期结果**:
- 控制台依次显示每个服务器的执行块（带分隔线 `═══════`）
- 每个服务器独立触发、轮询、生成报告
- 单个服务器失败不阻塞其他服务器（异常隔离）
- 最后输出跨服务器汇总表:
  ```
  ════════════════════════════════════════════════════════════════
                    跨服务器多项目测试结果汇总
  ════════════════════════════════════════════════════════════════
  ┌── [生产环境] (prod-server) ──────────────
  │  ...
  ┌── [测试环境] (test-server) ──────────────
  │  ...
  ════════════════════════════════════════════════════════════════
  汇总: 2个服务器 | X成功/Y失败
  ════════════════════════════════════════════════════════════════
  ```

### 2.5 跨服务器报告文件验证

```powershell
# 步骤 1: 检查报告目录结构
Get-ChildItem ".\test-results" -Recurse -File | Select-Object FullName

# 步骤 2: 检查每个服务器的子目录
Test-Path ".\test-results\prod-server"
Test-Path ".\test-results\test-server"

# 步骤 3: 检查跨服务器汇总文件
Test-Path ".\test-results\cross-server-summary.json"
Get-Content ".\test-results\cross-server-summary.json" | ConvertFrom-Json | Select-Object totalServers, successfulServers, failedServers
```

**预期结果**:
- 步骤 1: 显示 `test-results\prod-server\test-report-*.xml`、`test-results\test-server\test-report-*.xml`、`test-results\cross-server-summary.json`
- 步骤 2: 两个子目录都存在
- 步骤 3: 汇总文件存在，totalServers=2

### 2.6 `status` / `results` / `cancel` 命令的 `--server` 参数

```powershell
# 步骤 1: 触发一个测试并记下 BatchRunId
$batchId = (dotnet $CLI run --project 1 --server prod-server --timeout 60 | Select-String "Batch Run ID: (.+)").Matches.Groups[1].Value

# 步骤 2: 用 --server 查询状态
dotnet $CLI status $batchId --server prod-server

# 步骤 3: 用 --server 获取结果
dotnet $CLI results $batchId --server prod-server

# 步骤 4: 用 --server 取消（如果仍在运行）
dotnet $CLI cancel $batchId --force --server prod-server
```

**预期结果**:
- 所有命令使用指定服务器的 API 端点，正常返回数据

### 2.7 `report --server` 生成单服务器报告

```powershell
dotnet $CLI report <batchRunId> --format junit --output ".\test-results\my-report.xml" --server prod-server
```

**预期结果**:
- 生成 JUnit 格式报告到指定路径

### 2.8 Bug 修复验证：跨服务器汇总状态准确性

**此测试验证 Bug 1 修复（RunCommand.cs 第 92 行 typo）**

```powershell
# 步骤 1: 执行 --all-servers 并故意让一个服务器失败
# （例如用一个会失败的 projectId，或对未登录的服务器执行）

# 步骤 2: 检查 cross-server-summary.json 中每个服务器的 status 字段
$json = Get-Content ".\test-results\cross-server-summary.json" | ConvertFrom-Json
$json.serverResults | ForEach-Object { Write-Host "$($_.serverId): $($_.status)" }
```

**预期结果**:
- 成功的服务器 status = `"completed"`
- 失败的服务器 status = `"failed"`（**不是** `"completed"`）
- 如果全部显示 `"completed"` 即使有失败，说明 Bug 1 未修复

### 2.9 Bug 修复验证：summary 隔离准确性

**此测试验证 Bug 2 修复（_lastServerSummary 重置）**

```powershell
# 步骤 1: 配置两个服务器，第一个能正常返回结果，第二个会失败
# （例如第二个服务器用错误的项目 ID）

# 步骤 2: 执行 --all-servers
dotnet $CLI run --all-servers --ci --timeout 120

# 步骤 3: 检查 cross-server-summary.json
$json = Get-Content ".\test-results\cross-server-summary.json" | ConvertFrom-Json
$json.serverResults | ForEach-Object {
    Write-Host "$($_.serverId): summary=$($_.summary)"
}
```

**预期结果**:
- 第一个服务器有正确的 summary 数据
- 第二个失败的服务器 summary 为 `null`（不是第一个服务器的 summary 被错误复用）

---

## 三、测试三：CI/CD Pipeline 集成

### 3.1 YAML 语法验证

```powershell
# 确认 yaml 文件无语法错误（通过简单结构检查）
Select-String "stages:" "d:\Code\AI Testing\MCPPlaywright\azure-pipelines-cli.yml"
Select-String "RUN_MODE" "d:\Code\AI Testing\MCPPlaywright\azure-pipelines-cli.yml"
```

**预期结果**:
- 找到 `stages:` 行
- 找到 `RUN_MODE` 变量定义

### 3.2 RUN_MODE=single 模式验证（向后兼容）

**步骤**:

```powershell
# 步骤 1: 查看 yaml 中 RUN_MODE 默认值
Select-String "RUN_MODE" "d:\Code\AI Testing\MCPPlaywright\azure-pipelines-cli.yml" | Select-Object -First 2

# 步骤 2: 验证 RunTests stage 的条件分支
Get-Content "d:\Code\AI Testing\MCPPlaywright\azure-pipelines-cli.yml" | Select-String "all-servers"
```

**预期结果**:
- 默认值为 `'single'`
- 包含 `if [ "$(RUN_MODE)" = "all-servers" ]` 条件判断
- `else` 分支保持原有 `run --ci` 行为

### 3.3 RUN_MODE=all-servers 模式验证

**此测试在本地模拟 CI 行为（不实际触发 Azure DevOps 流水线）**

```powershell
# 步骤 1: 模拟 CI 环境变量
$env:MCP_TEST_SERVER = "http://143.64.213.113"
$env:MCP_TEST_LOGIN_URL = "http://143.64.213.113"
$env:MCP_TEST_PROJECT = "1"
$env:MCP_TEST_REPORT_DIR = ".\test-results-ci"

# 步骤 2: 模拟 CI 登录获取 token
$token = dotnet $CLI auth login "http://143.64.213.113" admin 123456 --output-token 2>&1 | Select-String -NotMatch "DEBUG:" | ForEach-Object { $_.ToString().Trim() }
$env:MCP_TEST_TOKEN = $token

# 步骤 3: 模拟 RUN_MODE=all-servers 执行
dotnet $CLI run --all-servers --ci --timeout 120

# 步骤 4: 验证报告目录结构（与 CI 中 PublishTestResults@2 的搜索模式一致）
Get-ChildItem ".\test-results-ci" -Recurse -Filter "test-report-*.xml"

# 步骤 5: 验证汇总报告
Test-Path ".\test-results-ci\cross-server-summary.json"

# 清理
Remove-Item Env:\MCP_TEST_SERVER, Env:\MCP_TEST_LOGIN_URL, Env:\MCP_TEST_PROJECT, Env:\MCP_TEST_REPORT_DIR, Env:\MCP_TEST_TOKEN
```

**预期结果**:
- 步骤 3: 测试正常执行
- 步骤 4: 找到 `test-report-*.xml` 文件（在根目录或 `{serverId}/` 子目录下）
- 步骤 5: `cross-server-summary.json` 存在

### 3.4 PublishTestResults@2 搜索路径验证

**验证 `**/test-report-*.xml` 模式能匹配多服务器子目录**

```powershell
# 在 test-results 目录下创建模拟文件结构
New-Item -ItemType Directory -Path ".\test-results-verify\server-a" -Force
New-Item -ItemType Directory -Path ".\test-results-verify\server-b" -Force
"dummy" | Out-File ".\test-results-verify\test-report-001.xml"
"dummy" | Out-File ".\test-results-verify\server-a\test-report-002.xml"
"dummy" | Out-File ".\test-results-verify\server-b\test-report-003.xml"

# 验证 glob 模式匹配（模拟 Azure DevOps 的 **/ 行为）
Get-ChildItem ".\test-results-verify" -Recurse -Filter "test-report-*.xml" | Measure-Object | Select-Object -ExpandProperty Count
# 应输出: 3（根目录 1 + 子目录 2）

# 清理
Remove-Item ".\test-results-verify" -Recurse -Force
```

**预期结果**: 找到 3 个文件，证明 `**/test-report-*.xml` 同时匹配根目录和 `{serverId}/` 子目录

---

## 四、已知限制与未实现功能

### 4.1 `results --all-servers` 未实现

**现状**: `results` 命令仅支持 `--server <id>` 参数，不支持 `--all-servers` 聚合查询。

**影响**: 无法通过单条命令汇总所有服务器的历史结果。需手动对每个服务器分别执行 `results`。

**任务文档要求**:
- `results --all-servers` 汇总所有服务器结果（任务文档 2.5 节）

**临时替代方案**:
```powershell
# 手动循环每个服务器
dotnet $CLI servers list  # 获取所有服务器 ID
dotnet $CLI results <batchId> --server prod-server
dotnet $CLI results <batchId> --server test-server
```

### 4.2 `cancel --all-servers` 未实现

**现状**: `cancel` 命令仅支持 `--server <id>` 参数，不支持 `--all-servers` 批量取消。

**临时替代方案**: 手动对每个服务器执行 `cancel`

### 4.3 `report --all-servers` 未实现

**现状**: `report` 命令仅支持 `--server <id>` 参数，不支持 `--all-servers` 汇总报告。

**说明**: `run --all-servers --ci` 已在执行时自动生成 `cross-server-summary.json`，所以跨服务器汇总报告功能部分可用（仅执行时生成，不支持历史批次查询）。

### 4.4 PrintFailedCases 在 `--all-servers` 模式下的 URL 问题

**现状**: 失败用例详情 URL 中的 `token` 参数使用默认服务器（legacy config）的 apiKey，而非当前执行服务器的 apiKey。

**影响**: `--all-servers` 模式下，失败用例的 "View Details" 链接可能无法免登录打开（token 不匹配）。

**规避**: 在 Web UI 中手动登录后查看失败详情，或对单个服务器用 `run --server <id> --ci` 执行。

### 4.5 ApiClient 的 DEBUG 日志

**现状**: `ApiClient.HandleResponse` 方法中有 `Console.Error.WriteLine($"  DEBUG: ...")` 调试日志输出到 stderr。

**影响**: CI 中 stderr 会被捕获，可能导致日志噪音。不影响功能正确性。

---

## 五、测试后清理

```powershell
# 步骤 1: 恢复配置文件
Move-Item ".mcp-test.yml.bak" ".mcp-test.yml" -Force

# 步骤 2: 清理用户级配置（可选，保留多服务器配置供后续使用）
# Remove-Item "$env:USERPROFILE\.mcp-test\config.yml" -Force
# Remove-Item "$env:USERPROFILE\.mcp-test\credentials.json" -Force

# 步骤 3: 清理测试报告目录
Remove-Item ".\test-results" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item ".\test-results-ci" -Recurse -Force -ErrorAction SilentlyContinue
```

---

## 六、测试结果汇总表

| 测试编号 | 测试项 | 结果 (✓/✗) | 备注 |
|---------|--------|-----------|------|
| 1.1 | 旧配置自动迁移 | | |
| 1.2 | 多服务器配置添加 | | |
| 1.3 | 服务器详情查看 | | |
| 1.4 | 多服务器凭证隔离 | | |
| 1.5 | 当前上下文切换 | | |
| 1.6 | 服务器删除 | | |
| 1.7 | 环境变量覆盖 | | |
| 2.1 | --server 参数（查询类命令） | | |
| 2.2 | 不存在的服务器（负向） | | |
| 2.3 | run --server 单服务器 | | |
| 2.4 | run --all-servers 批量执行 | | |
| 2.5 | 跨服务器报告文件结构 | | |
| 2.6 | status/results/cancel --server | | |
| 2.7 | report --server | | |
| 2.8 | Bug 1 修复验证（status 准确性） | | |
| 2.9 | Bug 2 修复验证（summary 隔离） | | |
| 3.1 | YAML 语法验证 | | |
| 3.2 | RUN_MODE=single 向后兼容 | | |
| 3.3 | RUN_MODE=all-servers 本地模拟 | | |
| 3.4 | PublishTestResults@2 路径匹配 | | |

---

## 七、发现的问题记录

> 如测试中发现新问题，请在此记录

| 问题编号 | 问题描述 | 严重程度 | 复现步骤 | 状态 |
|---------|---------|--------|---------|------|
| | | | | |

---

*文档生成时间: 2026-07-04 | CLI 构建版本: Release (0 errors, 2 NU1900 warnings)*
