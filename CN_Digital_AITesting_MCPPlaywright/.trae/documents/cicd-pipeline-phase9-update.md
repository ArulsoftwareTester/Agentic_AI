# CI/CD Pipeline 集成（阶段 9）+ 最终验证 实施计划

## Summary

按 `MCP-Test-CLI-CICD-Task-Plan.md` 完成三大核心需求的最后一环：CI/CD Pipeline 集成。前两大需求（多项目配置与集中管理、CLI 命令增强第一阶段）的代码实现（阶段 1-8）已在前序会话中完成并通过编译验证，本计划聚焦于剩余的阶段 9（更新 `azure-pipelines-cli.yml`）和最终编译验证。

## Current State Analysis（基于实际探索）

### 阶段 1-8 实现状态：✅ 已完成

通过实际读取代码确认（不是依据摘要假设）：

| 阶段 | 文件 | 状态 | 关键证据 |
|------|------|------|----------|
| 1 | [ConfigManager.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/McpTest.Cli/Infrastructure/ConfigManager.cs) | ✅ | `Servers`/`Current`/`FindServer()` + `MigrateLegacyToServers()` + `MCP_TEST_CURRENT_SERVER`/`MCP_TEST_CURRENT_PROJECT` 环境变量覆盖 |
| 2 | [ServerManager.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/McpTest.Cli/Infrastructure/ServerManager.cs) | ✅ | `ResolveServer`/`ResolveApiKey`/`ResolveProject`/`CreateApiClient`/`GetAllServers`/`SelectContext`/`AddServer`/`RemoveServer` 全部实现 |
| 3 | [CredentialStore.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/McpTest.Cli/Infrastructure/CredentialStore.cs) | ✅ | `MultiServerCredentialStore` 类已存在 |
| 4 | [ApiClient.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/McpTest.Cli/Infrastructure/ApiClient.cs) | ✅ | 工厂方法 `ApiClient.Create()` 已存在（被 RunCommand.cs 调用） |
| 5 | 9 个 Command 文件 | ✅ | RunCommand.cs 已实现 `ExecuteAllServersAsync` + `ExecuteForServerAsync`，serverRef 参数已贯穿 |
| 6 | [ServersCommand.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/McpTest.Cli/Commands/ServersCommand.cs) | ✅ | 文件存在 |
| 7 | [Program.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/McpTest.Cli/Program.cs) | ✅ | 第 49 行 `"servers" => await HandleServersCommand(args)`；第 546-547 行 `--all-servers` 参数解析 |
| 8 | [CrossServerSummaryReporter.cs](file:///d:/Code/AI%20Testing/MCPPlaywright/McpTest.Cli/Reporters/CrossServerSummaryReporter.cs) | ✅ | 完整实现，生成 `cross-server-summary.json` 并打印控制台汇总 |

### 阶段 9 实现状态：❌ 待实施

当前 [azure-pipelines-cli.yml](file:///d:/Code/AI%20Testing/MCPPlaywright/azure-pipelines-cli.yml) 现状（第 115-236 行）：

- **Stage 3 (RunTests)**：仅支持单服务器模式，第 190/192 行调用 `dotnet mcp-test.dll run --ci [--modules]`，无 `--all-servers` 选项
- **Stage 4 (PublishReports)**：使用 `PublishTestResults@2` 搜索 `**/test-report-*.xml`（该 glob 模式天然匹配 `{serverId}/test-report-*.xml` 子目录，无需修改），但缺少跨服务器汇总报告发布步骤

## Proposed Changes

### 变更 1：azure-pipelines-cli.yml 添加 `RUN_MODE` 变量

**位置**：`variables:` 段（约第 22-48 行之间，`TEST_MODULES` 附近）

**新增变量**：
```yaml
- name: RUN_MODE
  value: 'single'    # single | all-servers（multi 模式触发 --all-servers --ci）
```

**理由**：通过单一变量控制 CI 触发模式，无需修改流水线结构即可在单服务器与多服务器场景间切换，符合任务文档 4.1/4.2 节的双场景设计。

### 变更 2：RunTests stage 添加多服务器执行分支

**位置**：Stage 3 的 `Execute Tests` script 步骤（约第 126-202 行）

**修改方式**：在原 `run --ci` 调用前增加 `RUN_MODE` 条件分支：
- `RUN_MODE == "single"`（默认）：保持现有 `run --ci [--modules]` 行为，向后兼容
- `RUN_MODE == "all-servers"`：改为 `run --all-servers --ci`，CLI 内部会串行执行所有配置的服务器，并在 `$(REPORT_DIR)/{serverId}/` 下分目录存储报告，最终生成 `$(REPORT_DIR)/cross-server-summary.json`

**关键代码段**（替换第 189-193 行）：
```bash
if [ "$(RUN_MODE)" = "all-servers" ]; then
  echo ">> Running tests in ALL-SERVERS mode..."
  dotnet $(Pipeline.Workspace)/cli/mcp-test.dll run --all-servers --ci
else
  if [ -z "$(TEST_MODULES)" ]; then
    dotnet $(Pipeline.Workspace)/cli/mcp-test.dll run --ci
  else
    dotnet $(Pipeline.Workspace)/cli/mcp-test.dll run --ci --modules "$(TEST_MODULES)"
  fi
fi
```

**理由**：双模式设计让同一份 yaml 同时支持任务文档 4.1（单服务器）和 4.2（多服务器）两种场景，运维侧只需调整 `RUN_MODE` 变量组值即可切换，无需维护两份流水线。

### 变更 3：RunTests stage 增加报告目录列表（便于调试）

**位置**：第 198-199 行的 `ls -la $(REPORT_DIR)` 之后

**新增**：递归列出子目录，便于在多服务器模式下确认 `{serverId}/` 子目录是否生成。

```bash
echo ">> Recursive listing of report files..."
find $(REPORT_DIR) -type f -name "test-report-*" 2>/dev/null || true
find $(REPORT_DIR) -type f -name "cross-server-summary.json" 2>/dev/null || true
```

### 变更 4：PublishReports stage 添加跨服务器汇总报告发布步骤

**位置**：Stage 4 的 `PublishTestResults@2` 任务之后、`Upload Reports` 步骤之前（约第 233 行之后）

**新增步骤**：发布 `cross-server-summary.json` 为独立构建产物，方便外部系统（Jira/Teams）消费。

```yaml
- task: PublishBuildArtifacts@1
  displayName: 'Publish Cross-Server Summary'
  inputs:
    PathtoPublish: '$(Pipeline.Workspace)/test-results/cross-server-summary.json'
    ArtifactName: 'cross-server-summary'
    condition: failed()
  continueOnError: true
```

**注意**：使用 `condition: always()` 而非默认的 `succeeded()`，因为汇总报告在测试失败时同样需要发布（用于排查哪个服务器失败）。文件不存在时任务会跳过（`continueOnError: true`）。

### 变更 5：PublishTestResults@2 搜索路径（保持不变）

**位置**：第 224-232 行

**决策：不修改**。现有 `**/test-report-*.xml` 的 glob 双星号模式天然匹配：
- 单服务器：`/test-results/test-report-xxx.xml` ✓
- 多服务器：`/test-results/{serverId}/test-report-xxx.xml` ✓（双星号匹配任意层级子目录）

原计划文档提到的 `**/{serverId}/test-report-*.xml` 是字面量模式，反而无法匹配单服务器根目录文件，因此保持现有模式更通用。

### 变更 6：azure-pipelines-cli.yml 文件头注释补充

**位置**：第 1-10 行的用途说明段

**修改**：在用途说明中追加多服务器场景支持说明，便于运维理解新变量。

## Assumptions & Decisions

1. **不修改 Stage 1 (BuildCLI) 和 Stage 2 (DeployToTest)**：构建和部署逻辑与多服务器无关，保持现状
2. **不修改 `.mcp-test.yml`**：CI 中的多服务器配置通过环境变量 `MCP_TEST_CURRENT_SERVER` 或运行时 `--server`/`--all-servers` 参数注入，不依赖 yaml 静态配置（CI 凭证敏感，应走变量组）
3. **多服务器凭证在 CI 中的处理**：CI 中通过 `auth login` 获取单服务器 token 后通过 `MCP_TEST_TOKEN` 注入；若 CI 需要多服务器独立认证，需在 script 中循环调用 `servers login <id>`，这部分**不在本阶段实现**，留待后续运维按需配置
4. **RUN_MODE 默认 `single`**：保证现有流水线行为向后兼容，不破坏在用的单服务器 CI
5. **`--all-servers` 串行执行**：CLI 当前实现为串行（RunCommand.cs 第 65 行 `foreach`），CI 中无需特殊处理并发控制
6. **不引入新的 NuGet 包或外部依赖**：仅修改 yaml
7. **退出码语义**：`--all-servers` 模式下，任一服务器基础设施错误返回 `Error`，任一测试失败返回 `TestFailed`，全部成功返回 `Success`（已由 RunCommand.cs 第 116-120 行实现）

## Verification Steps

1. **YAML 语法验证**：使用 `python -c "import yaml; yaml.safe_load(open('azure-pipelines-cli.yml'))"` 或 Azure DevOps Pipeline 中的 yaml 验证器确认语法正确
2. **编译验证**：运行 `dotnet build McpTest.Cli/McpTest.Cli.csproj -c Release` 确认 0 错误（前序会话已确认，本次重新验证）
3. **变量切换验证**（仅文档级，不实际触发流水线）：
   - `RUN_MODE=single` → 流水线执行 `run --ci`（向后兼容）
   - `RUN_MODE=all-servers` → 流水线执行 `run --all-servers --ci`
4. **报告路径验证**：确认 `**/test-report-*.xml` 模式能同时匹配根目录和 `{serverId}/` 子目录的 xml 文件
5. **汇总报告产物验证**：多服务器模式下应生成 `cross-server-summary` artifact

## 关键约束

- 仅修改 `azure-pipelines-cli.yml` 一个文件，不触碰任何 .cs 代码
- 保持向后兼容：默认行为与修改前完全一致
- 不修改 `.mcp-test.yml`（CI 配置走环境变量，避免敏感信息入库）
- 遵循用户硬约束：CI/CD 仅限 Azure DevOps
