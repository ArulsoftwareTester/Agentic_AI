# 多服务器 CLI 命令增强实施计划

## Context

当前 McpTest.Cli 仅支持单服务器配置（`server`/`apiKey` 字段），无法满足两种业务场景：(A) 单服务器多子项目、(B) 多服务器多项目集中管理。任务文档 `MCP-Test-CLI-CICD-Task-Plan.md` 定义了三大核心需求：多项目配置、CLI 命令增强、CI/CD 集成。本计划在不破坏向后兼容的前提下，通过引入 `ServerManager`、扩展 `McpTestConfig` schema、新增 `servers` 命令组，实现多服务器支持。

## 实施阶段（按依赖顺序）

### 阶段 1: 配置 Schema 扩展
**文件:** [ConfigManager.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Infrastructure/ConfigManager.cs)

在 `McpTestConfig` 类中新增：
- `List<ServerEntry> Servers` — 服务器数组
- `CurrentContext Current` — 当前激活上下文 (server + project)
- `ServerEntry FindServer(string idOrName)` — 按 Id 精确匹配，再按 Name 模糊匹配

新增模型类：`ServerEntry`(Id/Name/Url/ApiKey/Description/Projects)、`ProjectEntry`(Id/Name/Modules/Environment)、`CurrentContext`(Server/Project)

**向后兼容:** `LoadConfig()` 末尾调用 `MigrateLegacyToServers(config)`，当 `Servers` 为空但 `Server` 有值时，自动合成 `default-server` 条目。`Merge()` 方法新增 `servers[]` 整体替换逻辑和 `current` 字段合并。

### 阶段 2: ServerManager
**新文件:** [ServerManager.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Infrastructure/ServerManager.cs)

核心方法：
- `ServerEntry ResolveServer(string serverRef = null)` — 解析顺序：`--server` 参数 > `current.server` > 旧 `server` 字段
- `string ResolveApiKey(ServerEntry server)` — 解析顺序：`server.ApiKey` > 凭证存储 > 旧 `config.ApiKey`
- `ProjectEntry ResolveProject(ServerEntry server, string projectRef)` — 解析项目归属
- `ApiClient CreateApiClient(string serverRef = null)` — 工厂方法，创建指向特定服务器的 ApiClient
- `List<ServerEntry> GetAllServers()` — 获取所有服务器
- `void SelectContext(string serverId, string projectRef)` / `AddServer()` / `RemoveServer()` — 配置管理

### 阶段 3: 多服务器凭证存储
**文件:** [CredentialStore.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Infrastructure/CredentialStore.cs)

新增 `MultiServerCredentialStore` 类（JSON 格式存储于 `~/.mcp-test/credentials.json`）：
- `Save(string serverId, string token)` / `Load(string serverId)` / `Remove(string serverId)`
- 旧 `CredentialStore` 类保留不动（向后兼容）

### 阶段 4: ApiClient 工厂方法
**文件:** [ApiClient.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Infrastructure/ApiClient.cs)

- 提取 HttpClient 初始化逻辑为私有方法
- 新增静态工厂 `ApiClient.Create(string serverUrl, string apiKey, int timeoutSeconds)`
- 现有 `ApiClient(ConfigManager)` 构造函数保持不变（向后兼容）

### 阶段 5: 命令增强（添加 `--server` 参数）

**统一模式:** 每个命令的 `ExecuteAsync` 新增 `string serverRef = null` 参数，内部用 `ServerManager` 解析服务器和凭证，通过 `ApiClient.Create()` 构造客户端。

| 文件 | 修改内容 |
|------|----------|
| [RunCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Commands/RunCommand.cs) | 新增 `serverRef` + `allServers` 参数；`--all-servers` 模式循环执行每个服务器，单服务器失败不阻塞其他 |
| [StatusCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Commands/StatusCommand.cs) | 新增 `serverRef` 参数 |
| [ResultsCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Commands/ResultsCommand.cs) | 新增 `serverRef` + `allServers` 参数 |
| [CancelCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Commands/CancelCommand.cs) | 新增 `serverRef` + `allServers` 参数 |
| [ReportCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Commands/ReportCommand.cs) | 新增 `serverRef` + `allServers` 参数 |
| [ProjectsCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Commands/ProjectsCommand.cs) | 新增 `serverRef` 参数 |
| [ModulesCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Commands/ModulesCommand.cs) | 新增 `serverRef` 参数 |
| [SuitesCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Commands/SuitesCommand.cs) | 新增 `serverRef` 参数 |
| [EnvironmentsCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Commands/EnvironmentsCommand.cs) | 新增 `serverRef` 参数 |

`--all-servers` 执行策略：**串行执行**，每个服务器独立 try-catch，结果聚合为 `List<ServerRunResult>`。退出码：任一服务器测试失败→`TestFailed`；任一基础设施错误→`Error`；全部通过→`Success`。

### 阶段 6: ServersCommand 命令组
**新文件:** [ServersCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Commands/ServersCommand.cs)

子命令：`list` / `select <id>` / `show <id>` / `add --id --name --url` / `remove <id>` / `login <id> <user> <pwd>`

`login` 复用 `AuthCommand.LoginAndGetToken` 逻辑（提取为 public static 方法），登录成功后通过 `MultiServerCredentialStore.Save(serverId, token)` 存储。

### 阶段 7: Program.cs 路由更新
**文件:** [Program.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Program.cs)

- 主 switch 新增 `"servers" => await HandleServersCommand(args)`
- 每个 `Handle*Command` 的 for 循环新增 `--server` 和 `--all-servers` flag 解析
- 更新 `PrintHelp()` 和 `HandleCommandsCommand()` 帮助文本

### 阶段 8: 跨服务器报告聚合
**新文件:** [CrossServerSummaryReporter.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/mcptest.cli/Reporters/CrossServerSummaryReporter.cs)

生成 `cross-server-summary.json`，包含：服务器总数、成功/失败数、聚合统计（总测试/通过/失败/通过率）、每服务器详细结果。

**报告路径:** `--all-servers` 模式下，每服务器报告存于 `./test-results/{serverId}/`，汇总报告存于 `./test-results/cross-server-summary.json`。

### 阶段 9: CI/CD 流水线更新
**文件:** [azure-pipelines-cli.yml](file:///d:/Code/AI%20Testing/MCPPlaywright/azure-pipelines-cli.yml)

新增多服务器示例步骤，使用 `--all-servers --ci` 一键触发，更新 `PublishTestResults@2` 搜索 `**/{serverId}/test-report-*.xml`。

## 验证步骤

1. **向后兼容:** 旧 `.mcp-test.yml`（仅 `server:` 字段）执行 `mcp-test config show` 和 `mcp-test run --ci` 应正常工作
2. **服务器解析:** 配置 3 个服务器后，`ServerManager.ResolveServer(null)` 返回当前服务器，`ResolveServer("server-2")` 按 ID 返回
3. **凭证隔离:** 为两个服务器保存不同 token，`Load("server-a")` 和 `Load("server-b")` 返回不同值
4. **--server 参数:** `mcp-test status <batchId> --server prod` 连接到 prod 服务器
5. **--all-servers:** `mcp-test run --all-servers --ci` 配置 2 个服务器，验证都执行、报告分目录、汇总文件存在
6. **servers 命令组:** `servers add` → `servers list` → `servers select` → `servers login` 完整流程

## 关键约束
- 不引入新 NuGet 包（仅用 YamlDotNet + Newtonsoft.Json）
- 保持现有退出码约定（ExitCodes.cs）
- 保持现有 catch 块结构和 `ApiResponse<T>` 处理模式
- `--all-servers` 模式下单服务器失败不阻塞其他服务器
