# Orchestrator 缺失项清单
更新时间: 2026-06-06 (第二轮)

## 已完成

| # | 功能 | 状态 | 说明 |
|---|------|------|------|
| 1 | Run Standard | ✅ | 直接执行已标准化步骤，不调 Dify 标准化 |
| 2 | Run Start | ✅ | 先调 Dify StandardTestCase 标准化，再执行 |
| 3 | Run Lock | ✅ | 从 DB 取锁定脚本直接执行，支持 MCP 工具调用 |
| 4 | ExecuteTestCaseDirect API | ✅ | 绕过 AutoJob，C# 直接调用 Orchestrator |
| 5 | 双 MCP Server 支持 | ✅ | playwright_mcp + oneforma_mcp |
| 6 | MCP 工具路由 + LLM 降级 | ✅ | OrchestratorToolRouter + LLM fallback |
| 7 | IoC 知识库加载 | ✅ | IProjectKnowledgeProvider + KnowledgeProviderFactory |
| 8 | IoC 登录策略 | ✅ | ILoginStrategy + LoginStrategyFactory |
| 9 | Trace 埋点 | ✅ | 23+ 处 WriteTrace 覆盖全流程 |
| 10 | MCP 工具调用字段 | ✅ | MCPToolCallName/UseMCPToolCall/MCPToolCallInput 全链路 |
| 11 | OpenAI 凭据从数据库取 | ✅ | AIWorkFlowEntity 表 |
| 12 | SessionPool 架构 | ✅ | session_key + 两级并发控制 |
| 13 | AutoStepLock (部分步骤锁定) | ✅ | 已在 CaseExecutionOrchestrator.ResolveRouteAsync 中实现 |
| 14 | RunBatchGuid 一致性 | ✅ | OrchestratorEngine 创建 runHistory 时生成 RunBatchGuid |
| 15 | AutoJob runMode 传递 | ✅ | PostTestCaseToAIAgentJob 传入 runMode 参数 |
| 16 | AutoJob 废弃标注 | ✅ | PostTestCaseToAIAgentJob 已标注推荐使用 ExecuteTestCaseDirect API |

## Review 结果 (PM/BA/架构师/Tester 视角)

### 产品经理 (PM) 视角

| 问题 | 状态 | 说明 |
|------|------|------|
| 用户如何选择运行模式？ | ❌ 缺前端 UI | 前端页面还没有 Run Standard/Start/Lock 选择器 |
| 执行结果在哪里查看？ | ✅ | RunResult 写入 DB，前端可查看 |
| 执行耗时是否可追踪？ | ✅ | Trace 记录了各阶段耗时 |

### BA (业务分析师) 视角

| 问题 | 状态 | 说明 |
|------|------|------|
| Run Standard/Start/Lock 业务语义是否清晰？ | ✅ | API 入参 runMode 有注释说明 |
| Run Start 的标准化失败怎么办？ | ⚠️ 需降级 | 当前直接失败，建议加本地变量替换降级 |
| AutoStepLock 与 IsLockQuery 的区别是否清晰？ | ✅ | AutoStepLock=部分步骤锁定, IsLockQuery=整个 Case 锁定 |
| 批量执行是否支持？ | ✅ | RunBatchGuid 已支持，PreprocessService 已有批量逻辑 |

### 架构师视角

| 问题 | 状态 | 说明 |
|------|------|------|
| RunGuid/RunBatchGuid 一致性 | ✅ 已修复 | OrchestratorEngine 现在生成 RunBatchGuid |
| OrchestratorEngine DI 注册 | ❌ 未做 | 手动 new，未走 DI 容器 |
| 循环防护 | ⚠️ 部分 | 有 maxSteps 限制，缺全局超时 |
| MCP Server 不可用时的降级 | ⚠️ 部分 | AutoJob 有降级到 Dify，但 ExecuteTestCaseDirect 没有 |
| Trace 覆盖完整性 | ✅ | 23+ 处 WriteTrace，覆盖 Engine/Phase/Step/Route/Standardize |
| 命名一致性 (PascalCase vs camelCase) | ✅ | C# 遵循 PascalCase，JSON 字段遵循 snake_case (step_no, action) |

### Tester 视角

| 问题 | 状态 | 说明 |
|------|------|------|
| Run Standard 端到端测试 | ✅ | API 返回 Tag=1, Success=true |
| Run Lock 端到端测试 | ✅ | API 返回 Tag=1, Success=true |
| Run Start 端到端测试 | ✅ | API 返回 Tag=1, Success=true |
| MCP 调用链路验证 | ❌ 未验证 | 本地 MCP Server 未启动，无法验证 Phase2/Phase3 |
| 多步骤 Case 完整执行 | ❌ 未验证 | 需要启动 MCP Server 才能验证 |
| 并发执行测试 | ❌ 未验证 | 需要启动 MCP Server 才能验证 |

## 缺失项 (需要后续补充)

### P0 - 必须解决

| # | 缺失项 | 影响 | 建议 |
|---|--------|------|------|
| 1 | **MCP Server 本地未部署** | Phase2 登录和 Phase3 步骤执行会失败 | 需要在本地启动 playwright_mcp + oneforma_mcp + FastAPI |
| 2 | **Run Start 标准化 - Dify 不可用时降级** | Run Start 会直接失败 | 建议增加降级逻辑：Dify 不可用时回退到本地变量替换 |
| 3 | **Orchestrator 循环防护** | 可能导致无限循环 | 建议加 CancellationTokenSource + 总超时 (如 10 分钟) |

### P1 - 重要

| # | 缺失项 | 影响 | 建议 |
|---|--------|------|------|
| 4 | **Orchestrator DI 注册** | 手动 new，未走 DI 容器 | 在 Startup.cs 中注册为 Scoped 服务 |
| 5 | **OrchestratorToolRouter 规则不完整** | 只有 OneForma 项目的路由规则 | 需要为 Flow/Intune/UPS 项目补充规则 |
| 6 | **前端 Run Mode 选择** | 用户无法在 UI 选择运行模式 | 前端测试用例执行页面增加运行模式选择器 |
| 7 | **ExecuteTestCaseDirect MCP 降级** | MCP 不可用时直接失败 | 参考 AutoJob 的降级逻辑，加 Dify 回退 |

### P2 - 改进

| # | 缺失项 | 影响 | 建议 |
|---|--------|------|------|
| 8 | **单元测试** | 核心模块缺少单元测试 | 为 OrchestratorEngine、StepExecutor、ToolRouter 编写 |
| 9 | **Orchestrator 健康检查** | 无法检查 MCP Server 连通性 | 增加 /api/orchestrator/health 端点 |
| 10 | **并发执行多 TestCase** | 一次只能执行一个 TestCase | SessionPool 已支持，OrchestratorEngine 未实现并发调度 |
| 11 | **视频录制** | DomeFileUrl 已保存但触发逻辑未验证 | 需要端到端验证 |

## 配置依赖

| 配置项 | 当前值 | 是否必须 |
|--------|--------|----------|
| Orchestrator:MCP:BaseUrl | http://localhost:8000 | ✅ MCP Server 必须运行 |
| Orchestrator:MCP:OneFormaMcpEndpoint | http://localhost:8000/oneforma/mcp | ✅ oneforma_mcp 端点 |
| Orchestrator:OpenAI:BaseUrl | http://159.27.51.86:8090/v1 | ✅ OpenAI 兼容 API |
| Orchestrator:OpenAI:Model | gpt-4o | ✅ 模型名称 |
| AIWorkFlowEntity (DB) | StandardTestCase 工作流 | Run Start 需要 |
| AIWorkFlowEntity (DB) | OpenAI ApiKey | ✅ LLM 调用需要 |

## Dify 工作流使用情况

| 工作流 | 是否保留 | 说明 |
|--------|----------|------|
| GenerateAndRunTestCase_MCPTool | ❌ 已替代 | Orchestrator 直接执行，不再经过 Dify |
| OneForma_RunLockedTestCase | ❌ 已替代 | Orchestrator Run Lock 模式直接执行 |
| OneForma_MCPPlayRunner | ❌ 已替代 | Orchestrator 替代了 Dify 的迭代循环执行 |
| StandardTestCase | ✅ 保留 | Run Start 模式下仍需调 Dify 标准化 |
| AIGeneratePlaywright | ✅ 保留 | LLM 生成 Playwright 脚本 (Orchestrator 内部调用 OpenAI 替代) |
| ParameterCommentsProcessing | ✅ 保留 | 参数注释处理 |
| OptimizeCaseArchive | ✅ 保留 | 优化用例归档 |
| IdentifyEffectOnBreakingChange | ✅ 保留 | 识别破坏性变更影响 |
| GenerateTestCaseFromPRDFileV2 | ✅ 保留 | 从 PRD 生成测试用例 |
| Crawler | ✅ 保留 | 爬虫 |
| AnalyzeCaseRunIssueSummary | ✅ 保留 | 分析运行问题摘要 |
| AnalyzeCaseProblemCategory | ✅ 保留 | 分析问题分类 |

## 下一步行动

1. **启动本地 MCP Server** → 验证完整 MCP 调用链路
2. **补充 OrchestratorToolRouter 规则** → 覆盖 Flow/Intune/UPS 项目
3. **前端 Run Mode 选择器** → 用户可在 UI 选择运行模式
4. **DI 注册** → Startup.cs 注册 OrchestratorEngine
5. **单元测试** → 核心模块测试覆盖
