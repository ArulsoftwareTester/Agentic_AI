using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Net.Http;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 测试用例执行编排器 - 替代 Dify 执行工作流 (GenerateAndRunTestCase_MCPTool)
    ///
    /// 执行流程:
    ///   1. 路由决策: 根据 IsLockQuery / AutoStepLock 决定 LockRoute / AIRoute / AIWithLockedRoute
    ///   2. 变量替换: 按路由类型执行不同的变量替换策略
    ///   3. Phase1: 标准化 (AIRoute) 或直接解析 (LockRoute)
    ///   4. Phase2: 登录 (playwright_mcp.login)
    ///   5. Phase3: 逐步骤执行:
    ///       优先: oneforma_mcp 业务工具 → 生成确定性代码 (<1s)
    ///       降级: LLM 生成脚本 (5-15s)
    ///       两种代码最终都通过 playwright_mcp.execute_script 执行
    ///   6. Phase4: 关闭浏览器 (playwright_mcp.close_browser)
    ///
    /// 对比 Dify 工作流:
    ///   - 去掉了 Dify 中间层，C# 直接调 MCP Tool + OpenAI，减少 2-10min 的 Dify 往返延迟
    ///   - 去掉了 callback 回写，结果直接写 DB
    ///   - Phase3 优先调 oneforma_mcp 业务工具，省掉 Agent 推理 (5-15s → <1s)
    ///   - 支持 SessionPool 浏览器上下文复用
    /// </summary>
    public class CaseExecutionOrchestrator : IDisposable
    {
        private readonly OrchestratorPhaseExecutor _phaseExecutor;
        private readonly OrchestratorResultService _resultService;
        private readonly OrchestratorOpenAiService _openAiService;
        private readonly OrchestratorMcpService _mcpService;
        private readonly TestCaseRunHistoryEntityBLL _runHistoryBll = new();
        private readonly ExecutionTraceBLL _executionTraceBll = new();
        private readonly ILockStatusProvider _lockStatusProvider = new LockStatusProvider(
            new TestCaseBLL(), new TestCaseRunResultBLL());

        /// <summary>
        /// 旧构造函数 - 仅 REST 模式 (向后兼容)
        /// </summary>
        public CaseExecutionOrchestrator(string openAiBaseUrl, string openAiApiKey, string mcpBaseUrl)
            : this(openAiBaseUrl, openAiApiKey, mcpBaseUrl, null, null, "rest")
        {
        }

        /// <summary>
        /// 完整构造函数 - 支持双 MCP Server + 协议选择
        /// </summary>
        /// <param name="openAiBaseUrl">OpenAI API Base URL</param>
        /// <param name="openAiApiKey">OpenAI API Key</param>
        /// <param name="mcpBaseUrl">MCP Server 基础 URL (如 http://localhost:8000)</param>
        /// <param name="oneformaMcpEndpoint">oneforma_mcp 端点 URL (如 http://localhost:8000/oneforma/mcp)</param>
        /// <param name="playwrightMcpEndpoint">playwright_mcp 端点 URL (如 http://localhost:8000/api/mcp)</param>
        /// <param name="apiType">API 类型: "azure" 或 "openai"</param>
        /// <param name="apiVersion">Azure OpenAI API Version</param>
        /// <param name="deploymentName">Azure OpenAI Deployment Name</param>
        /// <param name="intentHintLoader">
        /// Task 8: IntentHint loader (db vs legacy_llm). When non-null and flag=db,
        /// Phase1 applies DB IntentHints onto each TestStep.IntentHint. When null,
        /// Phase1 skips the apply step (legacy_llm behavior).
        /// </param>
        public CaseExecutionOrchestrator(
            string openAiBaseUrl, string openAiApiKey, string mcpBaseUrl,
            string oneformaMcpEndpoint = null, string playwrightMcpEndpoint = null,
            string apiType = "azure",
            string apiVersion = "2024-12-01-preview",
            string deploymentName = "gpt-4.1",
            string webApiBaseUrl = null,
            IntentHintLoader intentHintLoader = null)
        {
            var openAiClient = new HttpClient
            {
                BaseAddress = new Uri(openAiBaseUrl.TrimEnd('/')),
                Timeout = TimeSpan.FromMinutes(OrchestratorConstants.OPENAI_TIMEOUT_MINUTES)
            };

            _openAiService = new OrchestratorOpenAiService(openAiClient, openAiApiKey,
                apiType, apiVersion, deploymentName);

            _mcpService = new OrchestratorMcpService(
                playwrightMcpEndpoint: playwrightMcpEndpoint ?? $"{mcpBaseUrl.TrimEnd('/')}/api/mcp",
                oneformaMcpEndpoint: oneformaMcpEndpoint);

            var runResultBll = new TestCaseRunResultBLL();
            var runHistoryBllLocal = new TestCaseRunHistoryEntityBLL();
            var currentRunningBll = new TestCaseCurrentRunningBLL();
            var executionTraceBllLocal = new ExecutionTraceBLL();
            var debugBll = new DebugInfoBLL();
            _resultService = new OrchestratorResultService(
                runResultBll, runHistoryBllLocal, currentRunningBll, executionTraceBllLocal, debugBll);

            _phaseExecutor = new OrchestratorPhaseExecutor(
                _openAiService, _mcpService, _resultService, _executionTraceBll, debugBll,
                webApiBaseUrl: webApiBaseUrl,
                intentHintLoader: intentHintLoader);
        }

        /// <summary>
        /// 注入录制基础设施（RecordingWaiter + RecordingCoordinator）。
        /// 由 OrchestratorEngine 在 EnsureOrchestrator 后调用，enableRecording=true 时启用录制模式。
        /// </summary>
        public void SetRecordingInfrastructure(
            RecordingWaiter waiter,
            RecordingCoordinator coordinator,
            bool enableRecording = true)
        {
            _phaseExecutor?.SetRecordingInfrastructure(waiter, coordinator, enableRecording);
        }

        public void Dispose()
        {
            _openAiService?.Dispose();
            _mcpService?.Dispose();
        }

        /// <summary>
        /// Keep a Copilot-owned Android case alive while its single full-case
        /// observe/act/verify request is in progress. The AutoJob zombie cleaner
        /// uses LastStepTime as an inactivity heartbeat; without periodic refresh,
        /// a healthy case that spends more than ten minutes in one step is marked
        /// failed even though Copilot is still using MCP.
        /// </summary>
        private async Task MaintainMobileCaseHeartbeatAsync(string runGuid, CancellationToken cancellationToken)
        {
            while (!cancellationToken.IsCancellationRequested)
            {
                try
                {
                    await Task.Delay(TimeSpan.FromSeconds(30), cancellationToken);
                }
                catch (OperationCanceledException)
                {
                    return;
                }

                try
                {
                    await _runHistoryBll.UpdateLastStepTimeAsync(runGuid, DateTime.Now);
                }
                catch (Exception heartbeatEx)
                {
                    LogHelper.Warn(
                        $"[MobileCaseHeartbeat] runGuid={runGuid}: update failed (non-fatal): {heartbeatEx.Message}");
                }
            }
        }

        private static string SanitizeText(string input)
        {
            if (string.IsNullOrEmpty(input)) return "";
            return input.Replace("\r", "").Replace("\n", " ");
        }

        public virtual async Task<CaseExecutionResult> ExecuteCaseAsync(
            Dictionary<string, string> inputs,
            long projectId,
            CancellationToken cancellationToken = default)
        {
            var runGuid = inputs.GetValueOrDefault("runGuid", "");
            var testCaseId = long.TryParse(
                inputs.GetValueOrDefault("testCaseId", "0"), out var tcid) ? tcid : 0;
            var suiteId = 0L;
            var environmentId = long.TryParse(
                inputs.GetValueOrDefault("environmentId", "0"), out var envid) ? envid : 0;

            var execResult = new CaseExecutionResult();

            /* Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
             * These variables are declared BEFORE the try block so the catch blocks
             * (which call AbortRunAsync) can reference them. AbortRunAsync needs
             * runHistoryEntity / scheme / testCase / certificate to perform the atomic
             * abort (release session + set RunStatus=Finished+Blocked). */
            TData<TestCaseRunHistoryEntity> runHistoryEntity = null;
            string scheme = "";
            string testCase = "";
            string certificate = "";

            /* Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
             * Tracks whether THIS execution acquired the lock. The finally block only
             * releases the lock if this execution acquired it — prevents accidentally
             * releasing another execution's lock when TryAcquireRunLock returns false. */
            bool lockAcquired = false;

            try
            {
                var preloadedRunHistoryJson = inputs.GetValueOrDefault("_preloadedRunHistoryJson", "");
                if (!string.IsNullOrEmpty(preloadedRunHistoryJson))
                {
                    var preloadedRunHistory = JsonConvert.DeserializeObject<TestCaseRunHistoryEntity>(preloadedRunHistoryJson);
                    if (preloadedRunHistory != null)
                    {
                        suiteId = preloadedRunHistory.SuiteId;
                        environmentId = preloadedRunHistory.EnvironmentId;
                        runHistoryEntity = new TData<TestCaseRunHistoryEntity> { Data = preloadedRunHistory, Tag = 1 };
                    }
                }
                else
                {
                    runHistoryEntity = await _runHistoryBll.GetEntityByRunGuid(runGuid);
                    if (runHistoryEntity?.Data != null)
                    {
                        suiteId = runHistoryEntity.Data.SuiteId;
                        environmentId = runHistoryEntity.Data.EnvironmentId;
                    }
                }

                /* Task 2 (batch-run-first-step-latency): mark batch-mode active so
                 * subsequent GetOrCreatePlaywrightClient calls reuse a single shared
                 * McpProtocolClient (lazy-created on first use). Batch run cases
                 * execute serially, so the shared client doesn't need concurrency
                 * protection. RunHistoryEntity.RunBatchGuid is the batch identifier
                 * (one per batch); fall back to runGuid when RunBatchGuid is
                 * null/empty (single-case direct run path).
                 *
                 * Combined with McpProtocolClient.CallToolAsync only re-initializing
                 * when _sessionId is null or the previous call failed, this saves
                 * the ~4.1s JSON-RPC handshake cost on every CallToolAsync after
                 * the first one in the batch.
                 *
                 * The shared client is disposed by ClearBatchSharedContext in the
                 * finally block below. ReleaseCaseClient becomes a no-op in batch
                 * mode (it logs and returns without touching the shared client). */
                try
                {
                    var batchRunIdForMcp = runHistoryEntity?.Data?.RunBatchGuid;
                    if (string.IsNullOrEmpty(batchRunIdForMcp))
                    {
                        batchRunIdForMcp = runGuid;
                    }
                    _mcpService?.SetBatchSharedContext(batchRunIdForMcp);
                }
                catch (Exception batchCtxEx)
                {
                    LogHelper.Warn(
                        $"[Orchestrator] runGuid={runGuid}, SetBatchSharedContext failed (non-fatal): {batchCtxEx.Message}");
                }

                /* Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
                 * Acquire reentry lock to prevent AutoJob from re-dispatching this case concurrently.
                 * If acquisition fails, another execution path (AutoJob tick or DirectRun API)
                 * is already executing this case — return early to prevent duplicate execution.
                 * The lock is released in the finally block below (only if lockAcquired=true).
                 *
                 * P-Fix-SmoothBatchRun: pass projectId so the side index can support
                 * GetActiveRunCount(projectId) for per-project concurrency counting
                 * (used by AutoJob and DirectRun). Falls back to 0 if ProjectId is null
                 * (legacy data) — GetActiveRunCount will skip such locks when filtering. */
                long projectIdForLock = runHistoryEntity?.Data?.ProjectId ?? 0L;

                /* P-Fix-LockForward: 决策即占位 — if the dispatcher (DirectRun /
                 * AutoJob) already pre-acquired this run lock at its decision point,
                 * ADOPT it idempotently instead of re-acquiring. A second
                 * TryAcquireRunLock would fail against our own reservation and
                 * wrongly abort the execution. Adoption precondition: the lock for
                 * this exact (testCaseId, environmentId, suiteId) triple is still
                 * held and fresh. If the flag is set but the lock is gone (e.g.
                 * triple mismatch between dispatcher params and RunHistory, or the
                 * 10-min stale timeout evicted it mid-flight), fall through to the
                 * normal acquire path. */
                bool runLockPreAcquired = inputs.GetValueOrDefault("_runLockPreAcquired", "0") == "1";
                if (runLockPreAcquired && CaseReentryLockRegistry.HasActiveRunLock(testCaseId, environmentId, suiteId))
                {
                    lockAcquired = true;
                    LogHelper.Info(
                        $"[Orchestrator] runGuid={runGuid}: adopted pre-acquired run lock " +
                        $"from dispatcher (TestCaseId={testCaseId})");
                }
                else if (!CaseReentryLockRegistry.TryAcquireRunLock(testCaseId, environmentId, suiteId, projectIdForLock))
                {
                    LogHelper.Warn(
                        $"[Orchestrator] runGuid={runGuid}: reentry lock not acquired, " +
                        $"another execution is in progress, returning");
                    execResult.IsSuccess = false;
                    execResult.ErrorMessage = "Reentry lock not acquired — another execution is in progress";
                    return execResult;
                }
                else
                {
                    lockAcquired = true;
                }

                scheme = SanitizeText(inputs.GetValueOrDefault("module", ""));
                testCase = SanitizeText(inputs.GetValueOrDefault("testCase", ""));
                certificate = "";
                var testStepComplete = inputs.GetValueOrDefault("testStepComplete", "");
                var isMonitorStr = inputs.GetValueOrDefault("isMonitor", "1");

                var userCredentialsEncoded = inputs.GetValueOrDefault("userCredentials", "");

                var isMonitor = int.TryParse(isMonitorStr, out var im) ? im : 1;

                var requiresLoginStr = inputs.GetValueOrDefault("requiresLogin", "true");
                var requiresLogin = !bool.TryParse(requiresLoginStr, out var rl) || rl;

                var testPlatform = int.TryParse(inputs.GetValueOrDefault("platform", "0"), out var __testPlatform)
                    ? __testPlatform : 0;
                /* P-Appium-NoBrowser: App 平台无 Playwright 页面 — 走 requiresLogin=false 分支
                 * （跳过 McpLogin + 会话检查 + 登录步骤剔除），不再打开环境 URL 的浏览器。 */
                if (requiresLogin && AppiumExecutionGuards.ShouldSkipBrowserSession(testPlatform))
                {
                    requiresLogin = false;
                    LogHelper.Info(
                        $"[Orchestrator] runGuid={runGuid}, TestCaseId={testCaseId}: " +
                        $"app platform={testPlatform} — skipping browser login (no Playwright session)");
                }

                /* --- 运行模式 (由 OrchestratorEngine 传入) ---
                   "standard" = Run Standard (已标准化步骤直接执行)
                   "start"    = Run Start (需要标准化，走 AIRoute 或 AIWithLockedRoute)
                   "lock"     = Run Lock (强制走 LockRoute，从 DB 取锁定脚本) */
                var runMode = inputs.GetValueOrDefault("runMode", "standard");

                /* --- 路由决策: 决定走 LockRoute / AIRoute / AIWithLockedRoute ---
                   对应 PostTestCaseToAIAgentJob.PreExec_ResolveRoute 的逻辑
                   Run Lock 模式强制走 LockRoute */
                var preloadedTestCaseJson = inputs.GetValueOrDefault("_preloadedTestCaseJson", "");
                TestCaseEntity preloadedTestCase = null;
                if (!string.IsNullOrEmpty(preloadedTestCaseJson))
                {
                    preloadedTestCase = JsonConvert.DeserializeObject<TestCaseEntity>(preloadedTestCaseJson);
                }

                var routeDecision = await ResolveRouteAsync(testCaseId, runMode,
                    preloadedTestCase, runHistoryEntity?.Data);
                LogHelper.Info(
                    $"[Orchestrator] runGuid={runGuid}, testCaseId={testCaseId}, " +
                    $"RouteType={routeDecision.Type}, " +
                    $"LockedSteps={routeDecision.LockedStepNos?.Count ?? 0}");

                /* --- RunResult 保留策略：同一 Suite + TestCaseId + EnvironmentId 只保留最新一次 run 的结果 ---
                   在新 run 开始时，删除该 Suite + TestCaseId + EnvironmentId 下、RunGuid 不等于当前 runGuid 的旧记录
                   （不同环境可以有不同的 run 结果，所以 EnvironmentId 也作为分组键） */
                try
                {
                    var purgeBll = new TestCaseRunResultBLL();
                    int purged = await purgeBll.PurgeOldRunResults(suiteId, testCaseId, runGuid, environmentId);
                    if (purged > 0)
                    {
                        LogHelper.Info(
                            $"[Orchestrator] runGuid={runGuid}, testCaseId={testCaseId}, suiteId={suiteId}, envId={environmentId}: " +
                            $"Purged {purged} old RunResult records (kept only current runGuid)");
                    }
                    /* P-Fix-RunGuidResidue (2026-08-30): RunGuid is stable across retries
                     * (P-Fix-StopButtonGuidConsistency), so rows from earlier attempts under
                     * the SAME RunGuid escape the purge above. FinalizeRunStatus aggregates
                     * them into the current verdict → false "One or more steps did not pass"
                     * (evidence: runGuid=db93325f, current steps all passed but stale 09:13/
                     * 09:21 failure rows flipped the result). Delete them at attempt start. */
                    int staleDeleted = await purgeBll.DeleteStaleRowsByRunGuid(runGuid, testCaseId);
                    if (staleDeleted > 0)
                    {
                        LogHelper.Info(
                            $"[Orchestrator] runGuid={runGuid}, testCaseId={testCaseId}: " +
                            $"Deleted {staleDeleted} stale RunResult rows from previous attempts (same RunGuid)");
                    }
                }
                catch (Exception purgeEx)
                {
                    LogHelper.Warn(
                        $"[Orchestrator] runGuid={runGuid}, testCaseId={testCaseId}: " +
                        $"PurgeOldRunResults failed (non-fatal): {purgeEx.Message}");
                }

                await _executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "CaseExecutionOrchestrator", "Started",
                    startTime: DateTime.Now, endTime: DateTime.Now,
                    outputSnapshot: JsonConvert.SerializeObject(new
                    {
                        testCaseId, environmentId, projectId,
                        hasTestStepComplete = !string.IsNullOrEmpty(testStepComplete),
                        routeType = routeDecision.Type.ToString(),
                        lockedStepCount = routeDecision.LockedStepNos?.Count ?? 0
                    }));

                LogHelper.Info(
                    $"[Orchestrator] runGuid={runGuid}, testCaseId={testCaseId}");

                if (cancellationToken.IsCancellationRequested) return execResult;

                /* --- 变量替换: 按路由类型执行不同策略 ---
                   LockRoute: 仅替换锁定脚本变量 + 校验
                   AIWithLockedRoute: 统一替换 + 锁定脚本替换 + 注入
                   AIRoute: 统一变量替换 */
                testStepComplete = await _phaseExecutor.ReplaceVariablesAsync(
                    runGuid, suiteId, testCaseId, testStepComplete,
                    routeDecision.Type, routeDecision.LockedStepNos, _executionTraceBll);

                if (cancellationToken.IsCancellationRequested) return execResult;

                /* --- Phase1: 解析标准化步骤 ---
                   Standardization is handled by OpenAI direct call (OrchestratorEngine.StandardizeViaOpenAiAsync),
                   NOT by Orchestrator. All routes parse the already-standardized testStepComplete directly.
                   If testStepComplete is not structured JSON, it means standardization was skipped — fail early. */
                List<TestStep> steps;

                var decodedTestStepComplete = SecurityHelper.IsBase64String(testStepComplete)
                    ? SecurityHelper.Base64Decoded(testStepComplete)
                    : testStepComplete;
                // 用JSON解析替代格式启发式，支持 {"steps":[...]}, [{...}], Base64编码等所有格式
                bool isAlreadyStandardized = OrchestratorEngine.CheckTestStepCompleteIsStandardized(testStepComplete);
                var sourceInstructions = preloadedTestCase?.TestCaseDetail
                    ?? runHistoryEntity?.Data?.TestCaseDetail
                    ?? "";
                int numberedInstructionCount = string.IsNullOrWhiteSpace(sourceInstructions)
                    ? 0
                    : Regex.Matches(sourceInstructions, @"(?m)^\s*\d+[.)]\s+\S").Count;
                bool copilotMobileBootstrap = !isAlreadyStandardized
                    && testPlatform == 1
                    && numberedInstructionCount > 0;
                int originalTestStepCompleteLength = testStepComplete?.Length ?? 0;
                if (copilotMobileBootstrap)
                {
                    /* Imported Android cases can have complete numbered TestCaseDetail
                     * instructions while TestStepComplete is empty or an import placeholder.
                     * Keep those original instructions as the authoritative case_steps in
                     * Phase3, and use one synthetic carrier step only to enter the existing
                     * Copilot-owned mobile session. This does not execute a runner action. */
                    testStepComplete = JsonConvert.SerializeObject(new
                    {
                        steps = new[]
                        {
                            new
                            {
                                step_no = 1,
                                action = "Execute the numbered Android case instructions in case_context using the available mobile/Appium MCP tools; return an outcome for every original step.",
                                expectation = "Each original numbered instruction has a truthful Copilot outcome with its supporting action receipts."
                            }
                        }
                    });
                    decodedTestStepComplete = testStepComplete;
                    isAlreadyStandardized = true;
                    LogHelper.Warn(
                        $"[Orchestrator] runGuid={runGuid}, TestCaseId={testCaseId}: " +
                        $"bootstrapping Copilot full-case mobile handoff from {numberedInstructionCount} " +
                        $"numbered TestCaseDetail instructions; original TestStepComplete length={originalTestStepCompleteLength}.");
                }
                var tscPreview = testStepComplete?.Length > 200 ? testStepComplete.Substring(0, 200) : (testStepComplete ?? "null");
                var decodingMethod = SecurityHelper.IsBase64String(testStepComplete) ? "Base64" : "raw";
                await _executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "Phase1_Decision", isAlreadyStandardized ? "StandardizedJSON" : "NotJSON",
                    startTime: DateTime.Now, endTime: DateTime.Now,
                    outputSnapshot: JsonConvert.SerializeObject(new
                    {
                        testStepCompleteLength = testStepComplete?.Length ?? 0,
                        originalTestStepCompleteLength,
                        decodedLength = decodedTestStepComplete?.Length ?? 0,
                        isAlreadyStandardized,
                        copilotMobileBootstrap,
                        numberedInstructionCount,
                        decodingMethod,
                        tscPreview
                    }));

                if (!isAlreadyStandardized)
                {
                    var errorMsg = "testStepComplete is not standardized JSON. Please run standardization first (Run From Start or Dify workflow).";
                    await _executionTraceBll.WriteTraceAsync(
                        runGuid, suiteId, testCaseId,
                        "CaseExecutionOrchestrator", "Failed",
                        startTime: DateTime.Now, endTime: DateTime.Now,
                        errorMessage: errorMsg);
                    LogHelper.Error($"[Orchestrator] runGuid={runGuid}: testStepComplete is not standardized JSON");
                    await _resultService.WriteFailedEndAndCleanup(runGuid, runHistoryEntity,
                        scheme, testCase, certificate, testCaseId, environmentId, suiteId,
                        errorMsg, "Orchestrator: Not standardized");
                    execResult.ErrorMessage = errorMsg;
                    return execResult;
                }

                steps = await _phaseExecutor.Phase1_ParseStandardizedStepsAsync(
                    runGuid, suiteId, testCaseId, testStepComplete, _executionTraceBll,
                    /* P0: RunFromStart must strip lockedStepScript from JSON to guarantee
                       no stale locked scripts are executed, even if DB state is inconsistent. */
                    stripLockedScript: runMode == "start",
                    /* P1-NVR: 传入 projectId 让 Phase1 应用 IntentHintOverride 规则
                       修复 RunFromStart 模式下 wait_navigation 未注入的 bug */
                    projectId: projectId);

                if (steps.Count == 0)
                {
                    await _executionTraceBll.WriteTraceAsync(
                        runGuid, suiteId, testCaseId,
                        "CaseExecutionOrchestrator", "Failed",
                        startTime: DateTime.Now, endTime: DateTime.Now,
                        errorMessage: "Standardization result is empty",
                        outputSnapshot: JsonConvert.SerializeObject(new { testStepCompleteLength = testStepComplete?.Length ?? 0 }));
                    LogHelper.Error($"[Orchestrator] runGuid={runGuid}: Standardization result is empty (0 steps)");
                    await _resultService.WriteFailedEndAndCleanup(runGuid, runHistoryEntity,
                        scheme, testCase, certificate, testCaseId, environmentId, suiteId,
                        "Standardization result is empty", "Orchestrator: Empty steps");
                    execResult.ErrorMessage = "Standardization result is empty";
                    return execResult;
                }

                await _resultService.SaveRunResult(runGuid, scheme, testCase, certificate,
                    "Workflow formatted prompt words", "",
                    "",
                    "", "", "", testCaseId, environmentId, suiteId);

                if (cancellationToken.IsCancellationRequested) return execResult;

                /* 视频录制开关: 从 inputs 读取 Suite.DebugMode (默认 0) */
                var debugMode = byte.TryParse(
                    inputs.GetValueOrDefault("debugMode", "0"), out var dm) ? dm : (byte)0;

                /* Clear any stale EndRunSignal from a previous failed run.
                 * If a prior run set isFailure=True and EndRunAsync didn't clear
                 * it (e.g. process restart), the step loop would see a stale
                 * signal and skip ALL steps immediately. */
                ClosedLoopService.ClearEndRunSignal(runGuid);

                /* Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
                 * Phase 1+2: Atomic begin. BeginRunAsync executes Phase2_Login (creates
                 * Python session_pool[runGuid]) + session verification + login step removal.
                 * Returns false if Phase2 fails (rollback already done — WriteFailedEndAndCleanup
                 * + TryCloseBrowser). On false, return early (no Phase3). */
                if (!await BeginRunAsync(runGuid, testCaseId, environmentId, suiteId,
                        runHistoryEntity, scheme, testCase, certificate,
                        userCredentialsEncoded, isMonitor, steps, requiresLogin, debugMode))
                {
                    /* BeginRunAsync already wrote the specific login error to
                     * PostResult via WriteFailedEndAndCleanup (e.g. "Login failed:
                     * MCP login tool reported failure..."). Surface that here so
                     * the caller and front-end can see the actual error instead of
                     * the generic "see logs for details" (which requires NLog files
                     * that may not exist in all deployments). */
                    execResult.ErrorMessage = runHistoryEntity?.Data?.PostResult
                        ?? "Phase2_Login failed (see logs for details)";
                    return execResult;
                }

                if (cancellationToken.IsCancellationRequested) return execResult;

                CancellationTokenSource mobileCaseHeartbeatCts = null;
                Task mobileCaseHeartbeatTask = null;
                if (testPlatform == 1)
                {
                    mobileCaseHeartbeatCts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
                    mobileCaseHeartbeatTask = MaintainMobileCaseHeartbeatAsync(
                        runGuid, mobileCaseHeartbeatCts.Token);
                }

                List<StepExecutionResult> allStepResults;
                try
                {
                    allStepResults = await _phaseExecutor.Phase3_ExecuteStepsAsync(
                        runGuid, steps, scheme, testCase, certificate,
                        testCaseId, environmentId, suiteId, isMonitor,
                        cancellationToken, _executionTraceBll,
                        previousFailureSummary: inputs.GetValueOrDefault("previousFailureSummary", ""),
                        previousFailurePhase: inputs.GetValueOrDefault("previousFailurePhase", ""),
                        previousFailureDetails: inputs.GetValueOrDefault("previousFailureDetails", ""),
                        previousFailedSteps: inputs.GetValueOrDefault("previousFailedSteps", ""),
                        runMode: runMode,
                        projectId: projectId,
                        startUrl: preloadedTestCase?.StartUrl,
                        loginConfig: userCredentialsEncoded,
                        debugMode: debugMode,
                        testPlatform: testPlatform,
                        /* P-Role-DeviceRoute: Engine 已按 RoleId 组装（仅 App 平台）；无键 → null（零注入） */
                        deviceProfileBase64: inputs.GetValueOrDefault("deviceProfile"),
                        mobileCaseContext: testPlatform > 0 ? new JObject
                        {
                            ["run_guid"] = runGuid,
                            ["test_case_id"] = testCaseId,
                            ["environment_id"] = environmentId,
                            ["suite_id"] = suiteId,
                            ["instructions"] = preloadedTestCase?.TestCaseDetail ?? runHistoryEntity?.Data?.TestCaseDetail ?? "",
                            ["expected_result"] = preloadedTestCase?.ExpectedResult ?? runHistoryEntity?.Data?.ExpectedResult ?? "",
                            ["preconditions"] = preloadedTestCase?.Preconditions ?? runHistoryEntity?.Data?.Preconditions ?? ""
                        } : null);
                }
                finally
                {
                    if (mobileCaseHeartbeatCts != null)
                    {
                        mobileCaseHeartbeatCts.Cancel();
                        try { await mobileCaseHeartbeatTask; }
                        catch (OperationCanceledException) { /* expected when the case ends */ }
                        catch (Exception heartbeatEx)
                        {
                            LogHelper.Warn($"[MobileCaseHeartbeat] runGuid={runGuid}: heartbeat task ended: {heartbeatEx.Message}");
                        }
                        mobileCaseHeartbeatCts.Dispose();
                    }
                }

                /* Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
                 * Phase 4: Atomic end. EndRunAsync executes Phase4_CloseBrowser (release
                 * Python session) + SaveRunResult("end") + sediment flush + AutoLock +
                 * FinalizeRunStatus (RunStatus=Finished). Order matters: session release
                 * BEFORE RunStatus=Finished. */
                var reportedStepCount = testPlatform == 1 && allStepResults.Count > 0
                    ? allStepResults.Count
                    : steps.Count;
                await EndRunAsync(runGuid, testCaseId, environmentId, suiteId,
                    runHistoryEntity, scheme, testCase, certificate,
                    isMonitor, reportedStepCount, allStepResults, testPlatform);

                var passedCount = allStepResults.FindAll(r => r.Status == "passed").Count;
                var failedCount = allStepResults.FindAll(r => r.Status == "failed").Count;
                var skippedCount = allStepResults.FindAll(r => r.Status == "skipped").Count;

                execResult.TotalSteps = reportedStepCount;
                execResult.PassedSteps = passedCount;
                execResult.FailedSteps = failedCount;
                execResult.SkippedSteps = skippedCount;
                execResult.IsSuccess = failedCount == 0 && passedCount > 0;

                /* 失败时记录失败步骤详情，便于日志追踪 */
                if (!execResult.IsSuccess)
                {
                    var failedSteps = allStepResults.FindAll(r => r.Status == "failed");
                    if (failedSteps.Count > 0)
                    {
                        var failedStepDetails = string.Join("; ", failedSteps.ConvertAll(r =>
                            $"Step{r.StepNo}: {r.Reason ?? r.Status}"));
                        execResult.ErrorMessage = $"{failedCount}/{reportedStepCount} steps failed. Failed steps: {failedStepDetails}";
                    }
                    else
                    {
                        /* P-Fix-WarningEndRun: surface warning steps (e.g. L1Verify
                         * NAV_URL_UNCHANGED) in the terminal error message instead of
                         * the content-free "No steps passed" string — the old string
                         * gave downstream FailureAnalysis nothing to summarize, which
                         * left 229/243 batch failures with an empty IssueSummary. */
                        var warnedSteps = allStepResults.FindAll(r => r.Status == "warning");
                        if (warnedSteps.Count > 0)
                        {
                            var firstWarn = warnedSteps[0];
                            execResult.ErrorMessage =
                                $"No steps passed (passed={passedCount}, warning={warnedSteps.Count}, skipped={skippedCount}, total={reportedStepCount}); " +
                                $"first warning Step{firstWarn.StepNo}: {firstWarn.Reason ?? firstWarn.Status}" +
                                (string.IsNullOrEmpty(firstWarn.RootCauseCode)
                                    ? ""
                                    : $" ({firstWarn.RootCauseCode})");
                        }
                        else
                        {
                            execResult.ErrorMessage = $"No steps passed (passed={passedCount}, skipped={skippedCount}, total={reportedStepCount})";
                        }
                    }
                }

                LogHelper.Info(
                    $"[Orchestrator] runGuid={runGuid}, execution completed, {reportedStepCount} steps total, " +
                    $"{passedCount} passed, {failedCount} failed, {skippedCount} skipped, " +
                    $"isSuccess={execResult.IsSuccess}");
            }
            catch (OperationCanceledException)
            {
                LogHelper.Info($"[Orchestrator] runGuid={runGuid}, execution cancelled");
                /* Cancellation is a deliberate abort, not an exception. Use AbortRunAsync
                 * to release session + set RunStatus=Finished+Blocked atomically. */
                try
                {
                    await AbortRunAsync(runGuid, testCaseId, environmentId, suiteId,
                        runHistoryEntity, scheme, testCase, certificate,
                        "Execution cancelled");
                }
                catch (Exception abortEx)
                {
                    LogHelper.Error(
                        $"[Orchestrator] runGuid={runGuid}, AbortRunAsync failed (cancellation path): {abortEx.Message}");
                }
                execResult.ErrorMessage = "Execution cancelled";
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[Orchestrator] runGuid={runGuid}, execution failed: {ex.Message}");
                await _executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "CaseExecutionOrchestrator", "Failed",
                    startTime: DateTime.Now, endTime: DateTime.Now,
                    errorMessage: ex.Message);

                /* Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
                 * AbortRunAsync: Running → Finished+Blocked + release session. NO AutoLock
                 * (case didn't complete). Order matters: session release BEFORE
                 * RunStatus=Finished. */
                try
                {
                    await AbortRunAsync(runGuid, testCaseId, environmentId, suiteId,
                        runHistoryEntity, scheme, testCase, certificate,
                        ex.Message, ex);
                }
                catch (Exception abortEx)
                {
                    LogHelper.Error(
                        $"[Orchestrator] runGuid={runGuid}, AbortRunAsync failed: {abortEx.Message}");
                }

                /* 写入 Orchestrator 级别 DebugInfo */
                try
                {
                    var debugBll = new DebugInfoBLL();
                    var entries = new List<DebugInfoEntry>();

                    /* 检测基础设施崩溃：MCP Server 不可达 / 后端进程异常 */
                    if (IsInfrastructureCrash(ex))
                    {
                        entries.Add(DebugInfoCollector.InfrastructureCrash(
                            crashType: "INFRASTRUCTURE_CRASH",
                            message: ex.Message,
                            detail: $"Orchestrator caught infrastructure crash. Exception: {ex.GetType().Name}. " +
                                    $"Inner: {ex.InnerException?.Message ?? "(none)"}. " +
                                    $"Timestamp: {DateTime.Now:O}",
                            testCaseId: testCaseId,
                            runGuid: runGuid,
                            suggestion: "Check if MCP Server (8002) and Backend (5001) are running. " +
                                        "Review server logs for crash evidence. " +
                                        "If crashes recur, check memory usage and process termination sources."));
                        LogHelper.Error(
                            $"[Orchestrator] Infrastructure crash detected: runGuid={runGuid}, error={ex.Message}");
                    }

                    entries.Add(DebugInfoCollector.System(
                        ex,
                        context: "CaseExecutionOrchestrator unhandled exception",
                        testCaseId: testCaseId,
                        suggestion: "Check orchestrator logs for root cause"));

                    await debugBll.SaveDebugInfoAsync(suiteId, entries, runGuid);
                }
                catch (Exception debugEx)
                {
                    LogHelper.Warn($"[Orchestrator] DebugInfo write failed: {debugEx.Message}");
                }

                execResult.ErrorMessage = ex.Message;
            }
            finally
            {
                /* Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
                 * Always release the reentry lock, regardless of success/failure/exception.
                 * Only release if THIS execution acquired the lock (lockAcquired=true) —
                 * prevents accidentally releasing another execution's lock when
                 * TryAcquireRunLock returned false and we returned early. */
                if (lockAcquired)
                {
                    try
                    {
                        CaseReentryLockRegistry.ReleaseRunLock(testCaseId, environmentId, suiteId);
                    }
                    catch (Exception lockReleaseEx)
                    {
                        LogHelper.Warn(
                            $"[Orchestrator] runGuid={runGuid}, ReleaseRunLock failed (non-fatal): {lockReleaseEx.Message}");
                    }
                }

                /* P-PerCaseClient: release the per-case McpProtocolClient to prevent
                 * resource leaks. This runs after all catch blocks (which call
                 * TryCloseBrowser), so the client is still alive when close_browser
                 * needs it. The client is disposed here, not in TryCloseBrowser.
                 *
                 * Task 2 (batch-run-first-step-latency): in batch mode this is a
                 * no-op — the shared client is NOT in _perCasePlaywrightClients
                 * and is disposed by ClearBatchSharedContext below. */
                try
                {
                    _mcpService?.ReleaseCaseClient(runGuid);
                }
                catch (Exception releaseEx)
                {
                    LogHelper.Warn(
                        $"[Orchestrator] runGuid={runGuid}, failed to release per-case MCP client: {releaseEx.Message}");
                }

                /* Task 2 (batch-run-first-step-latency): counterpart of
                 * SetBatchSharedContext at the start of ExecuteCaseAsync.
                 * Disposes the batch-shared McpProtocolClient (if any was created)
                 * and clears _batchRunId so subsequent calls use the per-case
                 * client path. Safe to call when batch mode was never set (no-op). */
                try
                {
                    _mcpService?.ClearBatchSharedContext();
                }
                catch (Exception batchClearEx)
                {
                    LogHelper.Warn(
                        $"[Orchestrator] runGuid={runGuid}, ClearBatchSharedContext failed (non-fatal): {batchClearEx.Message}");
                }

                /* P-Phase2FailFast: clear the Phase2 failure marker to prevent the
                 * static dictionary from growing across runs. This runs on every
                 * exit path (success, failure, exception, cancellation).
                 * Spec: session-lifecycle-root-cause-fix/spec.md Change 2. */
                OrchestratorResultService.ClearPhase2Failed(runGuid);

                /* P-Fix-SlotLeakOnFailure (2026-08-31): release the StepFlagProgressTracker
                 * slot on EVERY exit path. ReleaseCase was previously only called at the end
                 * of EndRunAsync, so cases that exited via login-failure short-circuit,
                 * AbortRunAsync, or an unhandled exception kept their tracker entry (or the
                 * scheduler's launch-time placeholder) until the 10-min stale cleanup —
                 * throttling the scheduler for up to 10 minutes per failed case.
                 * Idempotent: TryRemove returns false when EndRunAsync already released. */
                try
                {
                    StepFlagProgressTracker.ReleaseCase(testCaseId, environmentId, suiteId);
                }
                catch (Exception trackerRelEx)
                {
                    LogHelper.Warn(
                        $"[FlagTracker] finally-block ReleaseCase failed (non-fatal): {trackerRelEx.Message}");
                }

                /* Spec: single-owner-session-lifecycle/spec.md Change 6 — Session Gate
                 * self-healing removed. No per-runGuid rebuild counter to clear anymore;
                 * the previous ClearSessionGateState call is no longer needed. */
            }

            return execResult;
        }

        #region Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
        ///
        /// Atomic entry: NoStart/Running → Running + create Python session via Phase2_Login.
        /// All operations succeed or rollback. Returns false if Phase2 fails (no Phase3).
        ///
        /// Extracted from ExecuteCaseAsync to guarantee that Python session_pool[runGuid]
        /// creation (Phase2_Login) and the RunStatus=Running state are bound together.
        /// On failure, rollback is performed (WriteFailedEndAndCleanup + TryCloseBrowser)
        /// so no orphan session remains.
        ///
        /// Architectural Invariant: after BeginRunAsync returns true, Python
        /// session_pool[runGuid] exists and RunHistory.RunStatus == Running.
        /// </summary>
        private async Task<bool> BeginRunAsync(
            string runGuid, long testCaseId, long environmentId, long suiteId,
            TData<TestCaseRunHistoryEntity> runHistoryEntity,
            string scheme, string testCase, string certificate,
            string userCredentialsEncoded, int isMonitor,
            List<TestStep> steps, bool requiresLogin, byte debugMode)
        {
            /* Phase2: Login (creates Python session_pool[runGuid])
             *
             * P0-LoginRetry: Retry on ERR_CONNECTION_REFUSED (frontend intermittently
             * unreachable). Evidence: batch run 60dcf7af had 69/100 cases fail with
             * ERR_CONNECTION_REFUSED during MCP login — health check gate passed at
             * startup but frontend went down mid-batch. Without retry, these cases
             * are permanently marked Failure with no chance to recover.
             *
             * Retry policy: 3 attempts, 30s interval. Only retries on connection
             * errors (ERR_CONNECTION_REFUSED, timeout). Authentication failures
             * (wrong credentials) are NOT retried. */
            const int LOGIN_MAX_RETRIES = 3;
            const int LOGIN_RETRY_INTERVAL_MS = 30000;
            Exception lastLoginEx = null;

            for (int loginAttempt = 1; loginAttempt <= LOGIN_MAX_RETRIES; loginAttempt++)
            {
                try
                {
                    await _phaseExecutor.Phase2_LoginAsync(
                        runGuid, suiteId, testCaseId, userCredentialsEncoded, isMonitor,
                        scheme, testCase, certificate, environmentId, steps.Count,
                        _executionTraceBll, requiresLogin, debugMode);
                    lastLoginEx = null;
                    break; // success
                }
                catch (Exception loginEx)
                {
                    lastLoginEx = loginEx;
                    bool isConnectionError = loginEx.Message.Contains("ERR_CONNECTION_REFUSED")
                        || loginEx.Message.Contains("ERR_CONNECTION_TIMED_OUT")
                        || loginEx.Message.Contains("net::ERR_");

                    if (!isConnectionError || loginAttempt == LOGIN_MAX_RETRIES)
                {
                    /* P2-LoginFailShortCircuit: Non-retryable error (auth failure) or
                     * retries exhausted — skip all remaining steps (don't enter Phase3
                     * step execution loop). Mark FailureCategory="LoginFailed" (a
                     * sentinel distinct from FailureClassifier ENV/TEST_DATA/EXEC
                     * categories — case never reached execution). N = steps.Count
                     * because Phase2 runs before any step execution, so all steps are
                     * remaining. PostResult is set from loginFailMessage by
                     * WriteFailedEndAndCleanup (which respects the pre-set category).
                     * Spec: batch-run-zero-pass-rate-fix Task 2. */
                    int skippedSteps = steps.Count;
                    string loginFailMessage = $"Login failed: {loginEx.Message}. {skippedSteps} steps skipped.";
                    if (runHistoryEntity?.Data != null)
                    {
                        runHistoryEntity.Data.FailureCategory = "LoginFailed";
                    }
                    OrchestratorResultService.MarkPhase2Failed(runGuid);
                    await _resultService.WriteFailedEndAndCleanup(runGuid, runHistoryEntity,
                        scheme, testCase, certificate, testCaseId, environmentId, suiteId,
                        loginFailMessage, "Orchestrator: Login failed");
                    /* P-Fix-LoginBrowserLeak (2026-08-31): close the browser session.
                     * BeginRunAsync's documented contract says failure rollback =
                     * "WriteFailedEndAndCleanup + TryCloseBrowser", but this path never
                     * called TryCloseBrowser. Phase2_LoginAsync may have already created
                     * session_pool[runGuid] (browser launched, login failed mid-way), so
                     * skipping the close leaked one browser per failed case — 54 login
                     * failures accumulated 100+ orphan chrome processes in batch 8d794698,
                     * exhausting the machine and cascading into step timeouts. */
                    await TryCloseBrowser(runGuid);
                    LogHelper.Error(
                        $"[Phase2_Login-P2] SHORT-CIRCUIT triggered: TestCaseId={testCaseId}, " +
                        $"skipping {skippedSteps} remaining steps (runGuid={runGuid}, " +
                        $"attempt {loginAttempt}/{LOGIN_MAX_RETRIES}, error={loginEx.Message}). " +
                        $"FailureCategory=LoginFailed set. PostResult='{loginFailMessage}'. " +
                        $"Phase3 step execution loop will NOT be entered.");
                    return false;
                }

                    /* Connection error — retry after delay */
                    LogHelper.Warn(
                        $"[Orchestrator] runGuid={runGuid}, Phase2 login attempt {loginAttempt}/{LOGIN_MAX_RETRIES} failed: {loginEx.Message}. " +
                        $"Retrying in {LOGIN_RETRY_INTERVAL_MS / 1000}s (connection error)...");
                    await Task.Delay(LOGIN_RETRY_INTERVAL_MS);
                }
            }

            if (lastLoginEx != null)
            {
                /* Should not reach here (loop handles all cases), but defensive guard.
                 * P2-LoginFailShortCircuit: same skip-remaining-steps + FailureCategory
                 * treatment as the in-loop failure path. Spec: batch-run-zero-pass-rate-fix Task 2. */
                int skippedSteps = steps.Count;
                string loginFailMessage = $"Login failed: {lastLoginEx.Message}. {skippedSteps} steps skipped.";
                if (runHistoryEntity?.Data != null)
                {
                    runHistoryEntity.Data.FailureCategory = "LoginFailed";
                }
                OrchestratorResultService.MarkPhase2Failed(runGuid);
                await _resultService.WriteFailedEndAndCleanup(runGuid, runHistoryEntity,
                    scheme, testCase, certificate, testCaseId, environmentId, suiteId,
                    loginFailMessage,
                    "Orchestrator: Login failed (retries exhausted)");
                /* P-Fix-LoginBrowserLeak (2026-08-31): same leak as the in-loop path —
                 * WriteFailedEndAndCleanup never closes the browser. See comment above. */
                await TryCloseBrowser(runGuid);
                LogHelper.Error(
                    $"[Phase2_Login-P2] SHORT-CIRCUIT triggered (retries exhausted): TestCaseId={testCaseId}, " +
                    $"skipping {skippedSteps} remaining steps (runGuid={runGuid}, " +
                    $"error={lastLoginEx.Message}). FailureCategory=LoginFailed set. " +
                    $"PostResult='{loginFailMessage}'. Phase3 step execution loop will NOT be entered.");
                return false;
            }

            /* P-Phase2FailFast: verify session exists after Phase2_Login (only when
             * login was actually performed). If Phase2 succeeded (no exception) but
             * the session is missing (e.g., login tool returned success but browser
             * didn't actually launch), skip Phase3 entirely. This prevents
             * "Session does not exist" errors in Phase3 Step1.
             * Spec: session-lifecycle-root-cause-fix/spec.md Change 2. */
            bool phase2SessionOk = !requiresLogin; /* if login skipped, no session to verify */
            if (requiresLogin)
            {
                try
                {
                    phase2SessionOk = await _mcpService.GetSessionStatusAsync(runGuid);
                }
                catch (Exception statusEx)
                {
                    LogHelper.Warn(
                        $"[Orchestrator] runGuid={runGuid}, Phase2 session status check failed: {statusEx.Message}");
                    phase2SessionOk = false;
                }
            }

            if (!phase2SessionOk)
            {
                /* P-Phase2FailFast: Phase2 failed to establish session — skip Phase3,
                 * write failure RunResult and clean up. TryCloseBrowser handles missing
                 * session gracefully (McpCloseBrowser returns empty if not found).
                 *
                 * P2-LoginFailShortCircuit: same skip-remaining-steps + FailureCategory
                 * treatment as the in-loop failure path. Spec: batch-run-zero-pass-rate-fix Task 2. */
                int skippedSteps = steps.Count;
                string loginFailMessage = $"Login failed: session not established. {skippedSteps} steps skipped.";
                if (runHistoryEntity?.Data != null)
                {
                    runHistoryEntity.Data.FailureCategory = "LoginFailed";
                }
                LogHelper.Error(
                    $"[Phase2_Login-P2] SHORT-CIRCUIT triggered (session not established): TestCaseId={testCaseId}, " +
                    $"skipping {skippedSteps} remaining steps (runGuid={runGuid}, " +
                    $"session status check returned false after login). FailureCategory=LoginFailed set. " +
                    $"PostResult='{loginFailMessage}'. Phase3 step execution loop will NOT be entered.");

                OrchestratorResultService.MarkPhase2Failed(runGuid);

                await _resultService.WriteFailedEndAndCleanup(
                    runGuid, runHistoryEntity, scheme, testCase, certificate,
                    testCaseId, environmentId, suiteId,
                    loginFailMessage,
                    "Orchestrator: Phase2 Fail-Fast");

                await TryCloseBrowser(runGuid);

                return false;
            }

            /* P-Fix-LoginSkip: Phase2 已通过 McpLogin 完成登录，从 steps 中移除 Login 步骤。
             * 否则 Phase3 会在已登录的 Dashboard 页面上走 AI 路径找登录表单 → 必然失败。
             * 不重新编号，保持 StepNo 与原始定义一致。 */
            if (requiresLogin)
            {
                var loginStepsBefore = steps.Count;
                steps.RemoveAll(s =>
                    !string.IsNullOrEmpty(s.Action) &&
                    (s.Action.ToLowerInvariant().StartsWith("login")
                     // P-Fix-CJKKeywords: 中英文双语 — 登录
                     || s.Action.StartsWith("登录", StringComparison.Ordinal)));
                if (steps.Count < loginStepsBefore)
                {
                    LogHelper.Info(
                        $"[Orchestrator] runGuid={runGuid}: Removed {loginStepsBefore - steps.Count} login step(s) " +
                        $"after Phase2 McpLogin success (steps: {loginStepsBefore} → {steps.Count})");
                }
            }

            LogHelper.Info(
                $"[Orchestrator] runGuid={runGuid}, BeginRunAsync: Phase2 succeeded, session established");

            // Intent-Aware Concurrent Scheduling: register case in StepFlagProgressTracker.
            // Spec: intent-aware-concurrent-scheduling Task 4.3.
            // Registered AFTER Phase2 login succeeds (case is now Running). Login steps
            // have already been removed from `steps` (P-Fix-LoginSkip) — they are not
            // reported via UpdateStepCompleted, so only Navigate steps remain relevant
            // for the Holding → Released transition. Advisory only — wrapped in try/catch.
            try
            {
                long projectIdForTracker = runHistoryEntity?.Data?.ProjectId ?? 0L;
                var loginNavigateStepNos = new List<int>();
                foreach (var s in steps)
                {
                    var hint = s.ParsedIntentHint;
                    var flag = StepFlagClassifier.Classify(hint);
                    if (flag == StepFlag.Login || flag == StepFlag.Navigate)
                        loginNavigateStepNos.Add(s.StepNo);
                }
                StepFlagProgressTracker.RegisterCase(
                    testCaseId, environmentId, suiteId,
                    projectIdForTracker,
                    steps.Count, loginNavigateStepNos);
            }
            catch (Exception regEx)
            {
                LogHelper.Warn($"[FlagTracker] RegisterCase failed (non-fatal): {regEx.Message}");
            }

            return true;
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
        ///
        /// Atomic exit: Running → Finished + release Python session via Phase4_CloseBrowser.
        /// Order matters: session release BEFORE RunStatus=Finished (so any concurrent caller
        /// seeing RunStatus=Finished knows session is already released).
        ///
        /// Extracted from ExecuteCaseAsync to guarantee that Python session_pool[runGuid]
        /// release (Phase4_CloseBrowser) and RunStatus=Finished transition are bound together
        /// in the same atomic method. This eliminates the drift window where RunStatus=Finished
        /// but session_pool[runGuid] still exists (or vice versa).
        ///
        /// Steps (in order):
        ///   1. Phase4_CloseBrowser (release session) — MUST be first
        ///   2. SaveRunResult("end") — write end marker (TryCloseLoopAsync sets signal)
        ///   3. Read healed step numbers (BEFORE FinalizeAsync clears them in finally)
        ///   4. FinalizeAsync (sediment flush — no state transition, no AutoLock)
        ///   5. AutoLockPassedStepsAsync + ConsolidateAsync (moved from ClosedLoopService.FinalizeAsync)
        ///   6. AutoLockHealedStepsAsync (moved from ClosedLoopService.FinalizeAsync, uses step 3 read)
        ///   7. FinalizeRunStatus (RunStatus=Finished, delete CurrentRunning) — MUST be after session release
        ///   8. ClearEndRunSignal (consume signal)
        /// </summary>
        private async Task EndRunAsync(
            string runGuid, long testCaseId, long environmentId, long suiteId,
            TData<TestCaseRunHistoryEntity> runHistoryEntity,
            string scheme, string testCase, string certificate,
            int isMonitor, int expectedStepCount,
            List<StepExecutionResult> allStepResults, int testPlatform = 0)
        {
            // Intent-Aware Concurrent Scheduling: mark case as Finishing (ONLY place
            // this is set). Spec: intent-aware-concurrent-scheduling Task 4.4.
            // Signals the scheduler that the case is in teardown and its slot will be
            // freed imminently by ReleaseCase at the end of this method.
            // Advisory only — wrapped in try/catch.
            try
            {
                StepFlagProgressTracker.MarkFinishing(
                    testCaseId, environmentId, suiteId);
            }
            catch (Exception finEx)
            {
                LogHelper.Warn($"[FlagTracker] MarkFinishing failed (non-fatal): {finEx.Message}");
            }

            /* ── Case 失败后 DOM 审计 (在关闭浏览器前执行) ──
             * 触发条件: 存在 failed 步骤
             * 目的: 捕获失败时的 DOM 状态，写入 DebugInfo
             *       供 view ai analysis 使用，提升诊断质量
             */
            var failedCountPreAudit = allStepResults.FindAll(r => r.Status == "failed").Count;
            if (failedCountPreAudit > 0 && !AppiumExecutionGuards.ShouldSkipBrowserSession(testPlatform))
            {
                await AuditDomOnCaseFailureAsync(runGuid, suiteId, testCaseId);
            }

            /* 1. Phase4_CloseBrowser — release Python session_pool[runGuid].
             * This MUST happen BEFORE RunStatus=Finished per spec invariant:
             * "session release BEFORE RunStatus=Finished (so any concurrent caller
             * seeing RunStatus=Finished knows session is already released)". */
            var closeBrowserStopwatch = Stopwatch.StartNew();
            string videoUrl = await _phaseExecutor.Phase4_CloseBrowserAsync(
                runGuid, suiteId, testCaseId, isMonitor, _executionTraceBll);
            LogHelper.Info(
                $"[ClosedLoopTiming] runGuid={runGuid}, Phase4_CloseBrowserAsync completed " +
                $"in {closeBrowserStopwatch.ElapsedMilliseconds}ms");

            /* 2. SaveRunResult("end") — write end marker. Internally calls
             * TryCloseLoopAsync which now sets _endRunSignal (no FinalizeAsync call).
             * The signal is redundant here (we're already in EndRunAsync) but harmless. */
            var endStepStopwatch = Stopwatch.StartNew();
            await _resultService.SaveRunResult(runGuid, scheme, testCase, certificate,
                "end", "", "", "", videoUrl, "",
                testCaseId, environmentId, suiteId);
            LogHelper.Info(
                $"[ClosedLoopTiming] runGuid={runGuid}, end RunResult persisted " +
                $"in {endStepStopwatch.ElapsedMilliseconds}ms");

            /* 3. Read healed step numbers BEFORE FinalizeAsync clears them in finally.
             * P1-B4 ordering: AutoLockHealedStepsAsync (step 6) needs the healed step
             * numbers, but FinalizeAsync (step 4) clears them in its finally block.
             * So we read them here (snapshot) and use the snapshot in step 6. */
            List<int> healedStepNosForAutoLock = ClosedLoopService.GetHealedStepNos(runGuid);

            /* 4. FinalizeAsync (sediment flush only — state transition + AutoLock removed).
             * Called BEFORE FinalizeRunStatus sets RunStatus=Finished, so the B5 fix guard
             * (skip if Finished) passes (RunStatus is still Running). */
            var closedLoopService = new ClosedLoopService();
            bool knownFailure = failedCountPreAudit > 0;
            try
            {
                await closedLoopService.FinalizeAsync(runGuid, testCaseId, environmentId, knownFailure);
            }
            catch (Exception finalizeEx)
            {
                LogHelper.Warn(
                    $"[Orchestrator] runGuid={runGuid}, EndRunAsync: FinalizeAsync (sediment flush) failed: {finalizeEx.Message}");
            }

            /* 5. AutoLockPassedStepsAsync + ConsolidateAsync (moved from ClosedLoopService.FinalizeAsync).
             * Batch-lock all passed business steps at run end. AutoLockPassedStepsAsync
             * internally checks AutoStepLock flag (R6) and skips when false.
             *
             * P-Fix-FailCaseNoConsolidate (Task 14.5, 2026-08-20):
             * ConsolidateAsync MUST be skipped when the case has failed steps.
             * Previously it was called unconditionally, computing
             *   shouldBeLockQuery = lockedStepCount >= actualTestStepCount
             * which could set IsLockQuery=true on a FAILED case (if prior runs had
             * locked enough steps). Once IsLockQuery=true, the next run uses
             * runMode=lock → skips standardization → failed case can never recover.
             * Evidence: 168 V9 cases stuck in IsLockQuery=true with RunResult=Failure,
             *           0 steps succeeded on re-run.
             * Fix: only consolidate when failedCountPreAudit == 0 (all steps passed). */
            var batchLockProcessor = new BatchLockProcessor();
            try
            {
                await batchLockProcessor.AutoLockPassedStepsAsync(runGuid, testCaseId, suiteId);
                LogHelper.Info($"[Orchestrator] runGuid={runGuid}, EndRunAsync: AutoLockPassedSteps completed");

                if (failedCountPreAudit == 0)
                {
                    await batchLockProcessor.ConsolidateAsync(testCaseId, null, suiteId);
                    LogHelper.Info($"[Orchestrator] runGuid={runGuid}, EndRunAsync: consolidate (post batch lock) completed (case all-passed)");
                }
                else
                {
                    LogHelper.Warn(
                        $"[Orchestrator] runGuid={runGuid}, EndRunAsync: SKIP ConsolidateAsync — case has {failedCountPreAudit} failed steps. " +
                        $"IsLockQuery left unchanged to allow RunFromStart re-run with standardization.");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[Orchestrator] runGuid={runGuid}, EndRunAsync: batch lock / consolidate failed: {ex.Message}");
            }

            /* 6. AutoLockHealedStepsAsync (moved from ClosedLoopService.FinalizeAsync).
             * Uses the healed step numbers snapshot from step 3 (FinalizeAsync already
             * cleared the cache in its finally block). Writes trial-period lock records
             * (LockVersion=1) for healed steps; 2nd heal upgrades to LockVersion=2. */
            if (healedStepNosForAutoLock.Count > 0 && runHistoryEntity?.Data != null)
            {
                try
                {
                    LogHelper.Info(
                        $"[Orchestrator] runGuid={runGuid}, EndRunAsync: calling AutoLockHealedStepsAsync " +
                        $"with healedStepNos=[{string.Join(",", healedStepNosForAutoLock)}]");
                    await batchLockProcessor.AutoLockHealedStepsAsync(
                        runHistoryEntity.Data.TestCaseId,
                        runHistoryEntity.Data.SuiteId,
                        runHistoryEntity.Data.RunGuid,
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                        runHistoryEntity.Data.TestStepComplete ?? string.Empty,
#pragma warning restore CS0618
                        healedStepNosForAutoLock);
                    LogHelper.Info(
                        $"[Orchestrator] runGuid={runGuid}, EndRunAsync: healed auto-lock completed");
                }
                catch (Exception ex)
                {
                    LogHelper.Error(
                        $"[Orchestrator] runGuid={runGuid}, EndRunAsync: healed auto-lock failed: {ex.Message}");
                }
            }

            /* 7. FinalizeRunStatus — Set RunStatus=Finished, RunResult=Success/Failure,
             * EndRunTime, PostResult, delete CurrentRunning. Session is already released
             * (step 1). This is the atomic state transition. */
            var finalizeStatusStopwatch = Stopwatch.StartNew();
            await _resultService.FinalizeRunStatus(runGuid, runHistoryEntity,
                testCaseId, environmentId, suiteId, expectedStepCount, allStepResults);
            LogHelper.Info(
                $"[ClosedLoopTiming] runGuid={runGuid}, RunHistory status finalized " +
                $"in {finalizeStatusStopwatch.ElapsedMilliseconds}ms");

            /* 8. ClearEndRunSignal — consume the signal set by TryCloseLoopAsync. */
            ClosedLoopService.ClearEndRunSignal(runGuid);

            // Intent-Aware Concurrent Scheduling: release the slot.
            // Spec: intent-aware-concurrent-scheduling Task 4.5.
            // Case has fully transitioned to Finished and all cleanup is done —
            // remove the entry from the tracker so the slot can be reused.
            // Advisory only — wrapped in try/catch.
            try
            {
                StepFlagProgressTracker.ReleaseCase(
                    testCaseId, environmentId, suiteId);
            }
            catch (Exception relEx)
            {
                LogHelper.Warn($"[FlagTracker] ReleaseCase failed (non-fatal): {relEx.Message}");
            }
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
        ///
        /// Atomic abort: Running → Finished+Blocked + release Python session via Phase4_CloseBrowser.
        /// Same as EndRunAsync but with RunResult=Blocked and NO AutoLock (case didn't complete).
        ///
        /// Order matters: session release BEFORE RunStatus=Finished.
        /// NO AutoLockPassedStepsAsync / AutoLockHealedStepsAsync — case didn't complete,
        /// so passed steps are not trustworthy for locking.
        /// </summary>
        private async Task AbortRunAsync(
            string runGuid, long testCaseId, long environmentId, long suiteId,
            TData<TestCaseRunHistoryEntity> runHistoryEntity,
            string scheme, string testCase, string certificate,
            string reason, Exception originalEx = null)
        {
            /* 1. TryCloseBrowser — release Python session_pool[runGuid].
             * This MUST happen BEFORE RunStatus=Finished per spec invariant. */
            await TryCloseBrowser(runGuid);

            /* 2. Set RunStatus=Finished, RunResult=Blocked, PostResult=reason.
             * Direct DB update (NOT via WriteFailedEndAndCleanup which sets RunResult=Failure).
             * Spec: AbortRunAsync uses RunResult=Blocked (not Failure) to distinguish
             * "case aborted due to exception" from "case completed but steps failed". */
            if (runHistoryEntity?.Data != null)
            {
                try
                {
                    if (runHistoryEntity.Data.RunResult == TestCaseRunResult.Cancelled)
                    {
                        LogHelper.Info(
                            $"[Orchestrator] runGuid={runGuid}, AbortRunAsync: run already cancelled, skipping state transition");
                    }
                    else
                    {
                        runHistoryEntity.Data.RunStatus = TestCaseRunStatus.Finished;
                        runHistoryEntity.Data.RunResult = TestCaseRunResult.Blocked;
                        runHistoryEntity.Data.EndRunTime = DateTime.Now;
                        runHistoryEntity.Data.PostResult = reason;

                        await _runHistoryBll.SaveForm(runHistoryEntity.Data);
                        LogHelper.Info(
                            $"[Orchestrator] runGuid={runGuid}, AbortRunAsync: RunStatus=Finished, RunResult=Blocked, PostResult set");
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Error(
                        $"[Orchestrator] runGuid={runGuid}, AbortRunAsync: failed to save RunHistory: {ex.Message}");
                }
            }
            else
            {
                /* Fallback for null runHistory: use WriteFailedEndAndCleanup (sets Failure).
                 * This preserves the existing catch-block behavior when runHistory is null. */
                await _resultService.WriteFailedEndAndCleanup(runGuid, null, scheme, testCase, certificate,
                    testCaseId, environmentId, suiteId, reason, "Orchestrator: Aborted");
            }

            /* 3. Delete CurrentRunning record. */
            try
            {
                var currentRunningBll = new TestCaseCurrentRunningBLL();
                await currentRunningBll.DeleteByTestCaseId(testCaseId, environmentId.ToString());
                LogHelper.Info(
                    $"[Orchestrator] runGuid={runGuid}, AbortRunAsync: deleted CurrentRunning record");
            }
            catch (Exception crEx)
            {
                LogHelper.Warn(
                    $"[Orchestrator] runGuid={runGuid}, AbortRunAsync: failed to delete CurrentRunning: {crEx.Message}");
            }

            /* 4. Clear healed-step cache (defensive — no AutoLock on abort, so just clear). */
            try
            {
                ClosedLoopService.ClearHealedStepNos(runGuid);
            }
            catch { /* non-fatal */ }

            /* 5. Clear sediments (defensive — no flush on abort, just clear to avoid leak). */
            try
            {
                CaseSedimentContext.ClearContext(runGuid);
            }
            catch { /* non-fatal */ }

            /* 6. ClearEndRunSignal — consume any pending signal. */
            ClosedLoopService.ClearEndRunSignal(runGuid);

            /* 7. NO AutoLockPassedStepsAsync / AutoLockHealedStepsAsync — case didn't complete
             * (per spec). Passed steps in an aborted case are not trustworthy for locking. */

            /* 8. Write ExecutionTrace for abort (for diagnostics). */
            try
            {
                await _executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "CaseExecutionOrchestrator", "Aborted",
                    startTime: DateTime.Now, endTime: DateTime.Now,
                    errorMessage: reason);
            }
            catch { /* non-fatal */ }
        }

        #endregion

        /// <summary>
        /// 路由决策 - 决定走 LockRoute / AIRoute / AIWithLockedRoute
        ///
        /// runMode 参数:
        ///   "lock"     = 强制走 LockRoute (Run Lock 模式)
        ///   "start"    = 走 AIRoute 或 AIWithLockedRoute (Run Start 模式)
        ///   "standard" = 根据数据库状态自动判断 (Run Standard 模式)
        /// </summary>
        private async Task<RouteDecision> ResolveRouteAsync(
            long testCaseId, string runMode = "standard",
            TestCaseEntity preloadedTestCase = null,
            TestCaseRunHistoryEntity preloadedRunHistory = null)
        {
            var route = new RouteDecision();

            if (runMode == "lock")
            {
                route.Type = RouteType.LockRoute;
                LogHelper.Info(
                    $"[RouteDecision] TestCaseId={testCaseId}, RunMode=lock → forced LockRoute");
                return route;
            }

            /* Original design: RunFromStart = full unlock, re-standardize from scratch.
             * RunFromStart must force pure AIRoute and never check lock records.
             * Locked scripts are only for AutoStepLock (RunStandard mode). */
            if (runMode == "start")
            {
                route.Type = RouteType.AIRoute;
                LogHelper.Info(
                    $"[RouteDecision] TestCaseId={testCaseId}, RunMode=start → AIRoute " +
                    "(full unlock, re-standardize from scratch)");
                return route;
            }

            bool isLockQuery = false;
            long suiteIdForLocks = preloadedRunHistory?.SuiteId ?? 0;
            if (preloadedRunHistory != null)
            {
                /* Tier B: RunHistory.IsLockQuery 为 Suite 级真相，不再读 TestCase.IsLockQuery */
                isLockQuery = preloadedRunHistory.IsLockQuery;
            }

            if (isLockQuery)
            {
                route.Type = RouteType.LockRoute;
                LogHelper.Info(
                    $"[RouteDecision] TestCaseId={testCaseId}, SuiteId={suiteIdForLocks}, RunHistory.IsLockQuery=true → LockRoute");
                return route;
            }

            bool autoStepLock = false;
            if (preloadedTestCase != null)
            {
                autoStepLock = preloadedTestCase.AutoStepLock;
            }
            else
            {
                var testCaseBll = new TestCaseBLL();
                var testCaseEntity = await testCaseBll.GetEntity(testCaseId);
                autoStepLock = testCaseEntity?.Data?.AutoStepLock == true;
            }

            if (autoStepLock)
            {
                var lockResult = await _lockStatusProvider.GetLockedStepsAsync(testCaseId, suiteIdForLocks);
                var lockedStepNos = lockResult.Data?
                    .Where(l => l.IsStepLock)
                    .Select(l => l.StepNo)
                    .ToHashSet() ?? new HashSet<int>();

                if (lockedStepNos.Count > 0)
                {
                    route.Type = RouteType.AIWithLockedRoute;
                    route.LockedStepNos = lockedStepNos;
                    LogHelper.Info(
                        $"[RouteDecision] TestCaseId={testCaseId}, SuiteId={suiteIdForLocks}, AutoStepLock=true, " +
                        $"{lockedStepNos.Count} locked steps → AIWithLockedRoute");
                    return route;
                }
            }

            route.Type = RouteType.AIRoute;
            LogHelper.Info(
                $"[RouteDecision] TestCaseId={testCaseId}, RunMode={runMode} → AIRoute");
            return route;
        }

        private async Task TryCloseBrowser(string runGuid)
        {
            try
            {
                LogHelper.Info($"[Orchestrator] runGuid={runGuid}, closing browser via MCP");
                await _mcpService.McpCloseBrowser(runGuid, 1);
                LogHelper.Info($"[Orchestrator] runGuid={runGuid}, browser closed successfully");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[Orchestrator] runGuid={runGuid}, failed to close browser: {ex.Message}");
            }
        }

        /// <summary>
        /// 判断异常是否为基础设施崩溃（MCP Server 不可达、连接被拒绝、超时等）。
        /// </summary>
        private static bool IsInfrastructureCrash(Exception ex)
        {
            if (ex == null) return false;
            var msg = ex.Message?.ToLowerInvariant() ?? "";
            if (ex is HttpRequestException) return true;
            if (ex is TaskCanceledException && !msg.Contains("cancel")) return true;
            if (ex is InvalidOperationException && msg.Contains("mcp tool")) return true;
            return msg.Contains("connection refused")
                || msg.Contains("no connection could be made")
                || msg.Contains("target machine actively refused")
                || msg.Contains("transport connection")
                || msg.Contains("browser has been closed")
                || msg.Contains("target page, context or browser has been closed");
        }

        /// <summary>
        /// Case 失败后 DOM 审计 - 在关闭浏览器前捕获当前页面 DOM 状态
        ///
        /// 触发条件: Case 存在 failed 步骤
        /// 执行流程:
        ///   1. 调用 MCP audit_dom 工具，获取当前页面 DOM 选择器计数
        ///   2. 将审计结果写入 DebugInfo (Category=DomAudit, Severity=Error)
        ///   3. view ai analysis 可基于审计结果给出更精准的诊断
        ///
        /// 非致命: 审计失败不影响主流程
        /// </summary>
        private async Task AuditDomOnCaseFailureAsync(
            string runGuid, long suiteId, long testCaseId)
        {
            try
            {
                LogHelper.Info(
                    $"[Orchestrator] runGuid={runGuid}, case failed, starting DOM audit " +
                    $"(before browser close, mode=full)");

                /* O3: Case 失败时用 full 模式，捕获 cell outerHTML + clickables 供离线诊断 */
                var auditResult = await _mcpService.McpAuditDom(runGuid, mode: "full");
                var auditStatus = auditResult?.GetValue("status")?.ToString() ?? "unknown";

                /* P0-C-Debug: 输出 auditResult 顶层 keys，确认 ExtractAuditResult 返回结构 */
                var topKeys = auditResult?.Properties().Select(p => p.Name).ToList() ?? new List<string>();
                LogHelper.Info(
                    $"[Orchestrator-P0C-Debug] runGuid={runGuid}, auditStatus={auditStatus}, " +
                    $"auditResult topKeys=[{string.Join(",", topKeys)}], " +
                    $"hasSummary={auditResult?.GetValue("summary") != null}, " +
                    $"hasResult={auditResult?.GetValue("result") != null}");

                /* 提取审计摘要和诊断线索 */
                string auditSummary;
                string diagnosticClue = null;
                string diagnosticClueJson = null;
                if (auditStatus == "passed" || auditStatus == "success")
                {
                    var summary = auditResult?.GetValue("summary");
                    /* P0-C: 如果顶层没有 summary，尝试从 result 子对象提取（ExtractAuditResult 可能返回外层） */
                    if (summary == null)
                    {
                        var resultToken = auditResult?.GetValue("result");
                        var innerResult = resultToken as JObject;
                        /* P0-C-Fix: result 可能是 JSON 字符串（execute_script 返回 json.dumps），
                         * 不是 JObject。需要手动解析字符串。 */
                        if (innerResult == null && resultToken is JValue rv && rv.Type == JTokenType.String)
                        {
                            var innerText = rv.Value<string>();
                            if (!string.IsNullOrEmpty(innerText) && innerText.TrimStart().StartsWith("{"))
                            {
                                try { innerResult = JObject.Parse(innerText); }
                                catch { /* innerText 不是合法 JSON */ }
                            }
                        }
                        summary = innerResult?.GetValue("summary");
                        LogHelper.Info(
                            $"[Orchestrator-P0C-Debug] runGuid={runGuid}, summary was null at top level, " +
                            $"resultTokenType={resultToken?.Type}, tried inner result: found={(summary != null)}");
                    }
                    if (summary != null)
                    {
                        auditSummary = summary.ToString(Formatting.None);
                        /* 生成诊断线索：检查关键选择器是否存在 */
                        var summaryObj = summary as JObject;
                        if (summaryObj == null && summary.Type == JTokenType.Object)
                        {
                            summaryObj = (JObject)summary;
                        }
                        diagnosticClue = BuildDomDiagnosticClue(summaryObj);
                        /* P0-D: 同时生成结构化 JSON 线索，供 AutoHealing 和分析工具消费 */
                        diagnosticClueJson = BuildDomDiagnosticClueJson(summaryObj);
                    }
                    else
                    {
                        auditSummary = auditResult?.ToString(Formatting.None) ?? "{}";
                    }
                }
                else
                {
                    auditSummary = $"Audit failed: {auditResult?.GetValue("error")?.ToString() ?? "unknown"}";
                }

                /* 截断以适应 DebugInfo.Detail 字段（MaxLength=2000） */
                if (auditSummary.Length > 1800)
                    auditSummary = auditSummary.Substring(0, 1800) + "...(truncated)";

                /* P0-D: 构建包含结构化 JSON 线索的 Detail，方便 AutoHealing 和分析工具消费。
                 * Detail 字段 MaxLength=2000，需精确控制总长度避免保存失败。
                 * 分配：header(40) + auditSummary(800) + clueJson(1100) + 分隔符(60) ≈ 2000 */
                string debugDetail;
                const int detailMaxLen = 2000;
                const string header = "DOM snapshot captured before browser close:\n";
                const string clueHeader = "\n\nDiagnosticClueJson:\n";

                if (!string.IsNullOrEmpty(diagnosticClueJson))
                {
                    /* 优先保留 clueJson（结构化数据更有价值），auditSummary 仅保留前 800 字符 */
                    int auditBudget = 800;
                    string auditPart = auditSummary.Length > auditBudget
                        ? auditSummary.Substring(0, auditBudget) + "...(truncated)"
                        : auditSummary;
                    int clueBudget = detailMaxLen - header.Length - auditPart.Length - clueHeader.Length - 20;
                    if (clueBudget < 200) clueBudget = 200;
                    string cluePart = diagnosticClueJson.Length > clueBudget
                        ? diagnosticClueJson.Substring(0, clueBudget) + "...(truncated)"
                        : diagnosticClueJson;
                    debugDetail = header + auditPart + clueHeader + cluePart;
                }
                else
                {
                    debugDetail = header + auditSummary;
                }
                /* 最终安全截断，确保不超 2000 */
                if (debugDetail.Length > detailMaxLen)
                    debugDetail = debugDetail.Substring(0, detailMaxLen - 3) + "...";

                /* 写入 DebugInfo，供 view ai analysis 使用
                 * Category=DomAudit, Severity=Error(2) 确保 errorEntries 收录
                 * StepNo=null 表示用例级审计，不绑定具体步骤 */
                var debugBll = new DebugInfoBLL();
                await debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                {
                    new DebugInfoEntry
                    {
                        Timestamp = DateTime.Now.ToString("O"),
                        TestCaseId = testCaseId,
                        Category = "DomAudit",
                        Severity = 2, /* Error - 确保 errorEntries 收录 */
                        Message = diagnosticClue ?? $"DOM audit after case failure (runGuid={runGuid})",
                        Detail = debugDetail,
                        Suggestion = diagnosticClue ?? "Check DOM selectors vs MCP tool expectations"
                    }
                }, runGuid);

                LogHelper.Info(
                    $"[Orchestrator] runGuid={runGuid}, DOM audit completed, " +
                    $"status={auditStatus}, written to DebugInfo, clue={diagnosticClue}");

                /* P0-A-Verify: 显式标记 clue 是否为空，便于日志过滤 */
                if (string.IsNullOrEmpty(diagnosticClue))
                {
                    LogHelper.Warn(
                        $"[Orchestrator-P0A-Verify] runGuid={runGuid}, clue is EMPTY — audit_dom captured nothing useful (likely framework mismatch, e.g. Fluent UI not scanned)");
                }
                else
                {
                    LogHelper.Info(
                        $"[Orchestrator-P0A-Verify] runGuid={runGuid}, clue is NON-EMPTY (len={diagnosticClue.Length}) — closed-loop has diagnostic signal");
                }
            }
            catch (Exception auditEx)
            {
                /* 审计失败不影响主流程 */
                LogHelper.Warn(
                    $"[Orchestrator] runGuid={runGuid}, DOM audit failed (non-fatal): {auditEx.Message}");
            }
        }

        /// <summary>
        /// 基于 DOM 审计结果生成诊断线索。
        ///
        /// 检查关键选择器计数，识别常见问题模式：
        /// - 下拉框未渲染（el-select-dropdown=0 但 el-select>0）
        /// - 表格未加载（el-table=0 或 ant-table=0）
        /// - 骨架屏未消失（skeleton-box>0）
        /// - 弹窗遮挡（ant-modal>0 或 el-modal>0）
        /// </summary>
        private static string BuildDomDiagnosticClue(JObject summary)
        {
            if (summary == null) return null;

            try
            {
                /* P0-C: 兼容两种 audit_dom 输出格式：
                 * - inline JS (旧): { selectors: { el-select: N, ... }, dropdown_labels: [...], ... }
                 * - scan_engine (新): { intune_framework_counts: { static_counts: { ms_Dropdown: N, ... } }, intune_ms_dropdowns: [...] }
                 * 统一提取到一个 selectors JObject 供后续诊断使用。 */
                var selectors = summary["selectors"] as JObject;
                var msDropdownDetails = summary["ms_dropdown_details"] as JArray;
                var intuneFrameworkCounts = summary["intune_framework_counts"] as JObject;
                var intuneMsDropdowns = summary["intune_ms_dropdowns"] as JArray;
                var intuneDetailsList = summary["intune_details_list"] as JArray;

                /* scan_engine 格式：从 static_counts 提取选择器计数 */
                if (selectors == null && intuneFrameworkCounts != null)
                {
                    selectors = intuneFrameworkCounts["static_counts"] as JObject;
                }

                if (selectors == null) return null;

                var clues = new List<string>();
                var pageInfo = summary["page_info"];
                if (pageInfo != null)
                {
                    var url = pageInfo["url"]?.ToString();
                    var title = pageInfo["title"]?.ToString();
                    clues.Add($"Page: {title} ({url})");
                }

                /* 下拉框诊断 - Element Plus / Ant Design */
                var elSelect = selectors["el-select"]?.Value<int>() ?? 0;
                var elSelectDropdown = selectors["el-select-dropdown"]?.Value<int>() ?? 0;
                var antSelect = selectors["ant-select"]?.Value<int>() ?? 0;
                var antSelectDropdown = selectors["ant-select-dropdown"]?.Value<int>() ?? 0;
                if (elSelect > 0 && elSelectDropdown == 0)
                    clues.Add($"⚠ Element Plus dropdown closed ({elSelect} el-select, 0 dropdown open)");
                if (antSelect > 0 && antSelectDropdown == 0)
                    clues.Add($"⚠ Ant Design dropdown closed ({antSelect} ant-select, 0 dropdown open)");

                /* P0-C: 下拉框诊断 - Fluent UI (Intune / Azure Portal) */
                var msDropdown = selectors["ms-Dropdown"]?.Value<int>() ?? 0;
                var msDropdownItems = selectors["ms-Dropdown-items"]?.Value<int>() ?? 0;
                var fuiDropdown = selectors["fui-Dropdown"]?.Value<int>() ?? 0;
                var msContextualMenu = selectors["ms-ContextualMenu"]?.Value<int>() ?? 0;
                var totalFluentDropdown = msDropdown + fuiDropdown;
                if (totalFluentDropdown > 0 && msDropdownItems == 0 && msContextualMenu == 0)
                    clues.Add($"⚠ Fluent UI dropdown closed ({totalFluentDropdown} ms-Dropdown/fui-Dropdown, 0 items open) — likely needs click to expand");

                /* P0-C: Fluent UI dropdown 标签（来自 ms_dropdown_details 或 intune_ms_dropdowns） */
                var fluentDropdownSource = msDropdownDetails ?? intuneMsDropdowns;
                if (fluentDropdownSource != null && fluentDropdownSource.Count > 0)
                {
                    var labels = new List<string>();
                    foreach (var item in fluentDropdownSource.Take(5))
                    {
                        var label = item["label"]?.ToString() ?? item["title"]?.ToString() ?? "";
                        var value = item["current_value"]?.ToString() ?? "";
                        labels.Add(string.IsNullOrEmpty(value) ? label : $"{label}={value}");
                    }
                    if (labels.Any(l => !string.IsNullOrEmpty(l)))
                        clues.Add($"Fluent UI Dropdowns: {string.Join(", ", labels.Where(l => !string.IsNullOrEmpty(l)))}");
                }

                /* 表格诊断 - Element Plus / Ant Design / Flow */
                var elTable = selectors["el-table"]?.Value<int>() ?? 0;
                var antTable = selectors["ant-table"]?.Value<int>() ?? 0;
                var proListTable = selectors["pro-list-table"]?.Value<int>() ?? 0;
                /* P0-C: 表格诊断 - Fluent UI (ms-DetailsList / azc-grid) */
                var msDetailsList = selectors["ms-DetailsList"]?.Value<int>() ?? 0;
                var azcGrid = selectors["azc-grid"]?.Value<int>() ?? 0;
                /* P-Fix-CssPrefixDiagnostic: also check native-table and project-prefixed tables.
                 * Projects with custom prefixCls (e.g., testing_coworker uses 'ai-testing') render
                 * antd Table with .{prefix}-table class, not .ant-table. The inner <table> elements
                 * are counted as native-table. Without this check, the diagnostic falsely reports
                 * "No table found" for pages that DO have tables (generation-execution inconsistency). */
                var nativeTable = selectors["native-table"]?.Value<int>() ?? 0;
                if (elTable == 0 && antTable == 0 && proListTable == 0 && msDetailsList == 0 && azcGrid == 0 && nativeTable == 0)
                    clues.Add("⚠ No table found on page (expected table for table_* operations)");

                /* P0-C: Fluent UI DetailsList 表头（来自 intune_details_list） */
                if (intuneDetailsList != null && intuneDetailsList.Count > 0)
                {
                    var firstTable = intuneDetailsList[0];
                    var headers = firstTable["headers"]?.ToString();
                    if (!string.IsNullOrEmpty(headers))
                        clues.Add($"Fluent UI Table headers: {headers}");
                }

                /* 骨架屏诊断 */
                var skeleton = selectors["skeleton-box"]?.Value<int>() ?? 0;
                if (skeleton > 0)
                    clues.Add($"⚠ Skeleton still visible ({skeleton} skeleton-box) - page not fully loaded");

                /* P0-C: Fluent UI Spinner 诊断 */
                var msSpinner = selectors["ms-Spinner"]?.Value<int>() ?? 0;
                if (msSpinner > 0)
                    clues.Add($"⚠ Fluent UI Spinner visible ({msSpinner} ms-Spinner) - page still loading");

                /* 弹窗诊断 - Element Plus / Ant Design */
                var antModal = selectors["ant-modal"]?.Value<int>() ?? 0;
                var elModal = selectors["el-modal"]?.Value<int>() ?? 0;
                if (antModal > 0)
                    clues.Add($"⚠ Ant modal open ({antModal} ant-modal) - may block interaction");
                if (elModal > 0)
                    clues.Add($"⚠ Element dialog open ({elModal} el-dialog) - may block interaction");

                /* P0-C: 弹窗诊断 - Fluent UI (ms-Dialog / fxs-popup) */
                var msDialog = selectors["ms-Dialog"]?.Value<int>() ?? 0;
                var fxsPopup = selectors["fxs-popup"]?.Value<int>() ?? 0;
                if (msDialog > 0)
                    clues.Add($"⚠ Fluent UI dialog open ({msDialog} ms-Dialog) - may block interaction");
                if (fxsPopup > 0)
                    clues.Add($"⚠ FxDashboard popup open ({fxsPopup} fxs-popup) - may block interaction");

                /* 下拉框标签 - Element Plus / Ant Design (testing_copilot_dropdown_id) */
                var dropdownLabels = summary["dropdown_labels"] as JArray;
                if (dropdownLabels != null && dropdownLabels.Count > 0)
                {
                    var labels = new List<string>();
                    foreach (var item in dropdownLabels.Take(5))
                    {
                        var id = item["id"]?.ToString();
                        var text = item["text"]?.ToString();
                        labels.Add($"{text}({id})");
                    }
                    clues.Add($"Dropdowns: {string.Join(", ", labels)}");
                }

                /* 表格表头 - Element Plus / Ant Design */
                var tableHeaders = summary["table_headers"] as JArray;
                if (tableHeaders != null && tableHeaders.Count > 0)
                {
                    var headers = tableHeaders.Take(8).Select(h => h.ToString()).ToList();
                    clues.Add($"Table headers: {string.Join(", ", headers)}");
                }

                /* P0-C: 框架检测 - 如果检测到 Fluent UI 组件，提示框架类型 */
                var fxsBlade = selectors["fxs-blade"]?.Value<int>() ?? 0;
                var fuiButton = selectors["fui-Button"]?.Value<int>() ?? 0;
                if (fxsBlade > 0 || fuiButton > 0 || msDetailsList > 0 || totalFluentDropdown > 0)
                {
                    clues.Add($"Framework: Fluent UI/FxDashboard (fxs-blade={fxsBlade}, fui-Button={fuiButton}, ms-DetailsList={msDetailsList}, ms-Dropdown={totalFluentDropdown})");
                }

                return clues.Count > 0 ? string.Join(" | ", clues) : null;
            }
            catch
            {
                return null;
            }
        }

        /// <summary>
        /// P0-D: 生成结构化 JSON 格式的诊断线索，供 AutoHealing 和分析工具消费。
        /// 与 BuildDomDiagnosticClue（人类可读文本）并行存在，字段对齐。
        /// 返回 null 表示无可用线索。
        /// </summary>
        private static string BuildDomDiagnosticClueJson(JObject summary)
        {
            if (summary == null) return null;

            try
            {
                /* P0-C: 兼容两种 audit_dom 输出格式（inline JS / scan_engine） */
                var selectors = summary["selectors"] as JObject;
                var msDropdownDetails = summary["ms_dropdown_details"] as JArray;
                var intuneFrameworkCounts = summary["intune_framework_counts"] as JObject;
                var intuneMsDropdowns = summary["intune_ms_dropdowns"] as JArray;
                var intuneDetailsList = summary["intune_details_list"] as JArray;

                if (selectors == null && intuneFrameworkCounts != null)
                    selectors = intuneFrameworkCounts["static_counts"] as JObject;

                if (selectors == null) return null;

                var clue = new JObject();

                /* 页面信息 */
                var pageInfo = summary["page_info"];
                if (pageInfo != null)
                {
                    clue["page"] = new JObject
                    {
                        ["url"] = pageInfo["url"]?.ToString() ?? "",
                        ["title"] = pageInfo["title"]?.ToString() ?? ""
                    };
                }

                /* 框架检测 */
                var fxsBlade = selectors["fxs-blade"]?.Value<int>() ?? 0;
                var fuiButton = selectors["fui-Button"]?.Value<int>() ?? 0;
                var msDetailsList = selectors["ms-DetailsList"]?.Value<int>() ?? 0;
                var msDropdown = selectors["ms-Dropdown"]?.Value<int>() ?? 0;
                var fuiDropdown = selectors["fui-Dropdown"]?.Value<int>() ?? 0;
                var elSelect = selectors["el-select"]?.Value<int>() ?? 0;
                var antSelect = selectors["ant-select"]?.Value<int>() ?? 0;
                var elTable = selectors["el-table"]?.Value<int>() ?? 0;
                var antTable = selectors["ant-table"]?.Value<int>() ?? 0;

                string frameworkName = "Unknown";
                if (fxsBlade > 0 || fuiButton > 0 || msDetailsList > 0 || msDropdown + fuiDropdown > 0)
                    frameworkName = "FluentUI";
                else if (elSelect > 0 || elTable > 0)
                    frameworkName = "ElementPlus";
                else if (antSelect > 0 || antTable > 0)
                    frameworkName = "AntDesign";

                clue["framework"] = new JObject
                {
                    ["name"] = frameworkName,
                    ["indicators"] = new JObject
                    {
                        ["fxs-blade"] = fxsBlade,
                        ["fui-Button"] = fuiButton,
                        ["ms-DetailsList"] = msDetailsList,
                        ["ms-Dropdown"] = msDropdown,
                        ["fui-Dropdown"] = fuiDropdown,
                        ["el-select"] = elSelect,
                        ["ant-select"] = antSelect,
                        ["el-table"] = elTable,
                        ["ant-table"] = antTable
                    }
                };

                /* 警告列表 */
                var warnings = new JArray();
                var elSelectDropdown = selectors["el-select-dropdown"]?.Value<int>() ?? 0;
                var antSelectDropdown = selectors["ant-select-dropdown"]?.Value<int>() ?? 0;
                var msDropdownItems = selectors["ms-Dropdown-items"]?.Value<int>() ?? 0;
                var msContextualMenu = selectors["ms-ContextualMenu"]?.Value<int>() ?? 0;
                var totalFluentDropdown = msDropdown + fuiDropdown;

                if (elSelect > 0 && elSelectDropdown == 0)
                    warnings.Add(new JObject { ["type"] = "dropdown_closed", ["framework"] = "ElementPlus", ["message"] = $"{elSelect} el-select, 0 dropdown open" });
                if (antSelect > 0 && antSelectDropdown == 0)
                    warnings.Add(new JObject { ["type"] = "dropdown_closed", ["framework"] = "AntDesign", ["message"] = $"{antSelect} ant-select, 0 dropdown open" });
                if (totalFluentDropdown > 0 && msDropdownItems == 0 && msContextualMenu == 0)
                    warnings.Add(new JObject { ["type"] = "dropdown_closed", ["framework"] = "FluentUI", ["message"] = $"{totalFluentDropdown} ms-Dropdown/fui-Dropdown, 0 items open" });

                var proListTable = selectors["pro-list-table"]?.Value<int>() ?? 0;
                var azcGrid = selectors["azc-grid"]?.Value<int>() ?? 0;
                /* P-Fix-CssPrefixDiagnostic: include native-table for custom prefixCls projects */
                var nativeTableWarn = selectors["native-table"]?.Value<int>() ?? 0;
                if (elTable == 0 && antTable == 0 && proListTable == 0 && msDetailsList == 0 && azcGrid == 0 && nativeTableWarn == 0)
                    warnings.Add(new JObject { ["type"] = "no_table", ["message"] = "No table found on page (expected table for table_* operations)" });

                var skeleton = selectors["skeleton-box"]?.Value<int>() ?? 0;
                if (skeleton > 0)
                    warnings.Add(new JObject { ["type"] = "skeleton", ["count"] = skeleton, ["message"] = "Skeleton still visible - page not fully loaded" });

                var msSpinner = selectors["ms-Spinner"]?.Value<int>() ?? 0;
                if (msSpinner > 0)
                    warnings.Add(new JObject { ["type"] = "spinner", ["count"] = msSpinner, ["message"] = "Fluent UI Spinner visible - page still loading" });

                var antModal = selectors["ant-modal"]?.Value<int>() ?? 0;
                var elModal = selectors["el-modal"]?.Value<int>() ?? 0;
                var msDialog = selectors["ms-Dialog"]?.Value<int>() ?? 0;
                var fxsPopup = selectors["fxs-popup"]?.Value<int>() ?? 0;
                if (antModal > 0)
                    warnings.Add(new JObject { ["type"] = "modal_open", ["framework"] = "AntDesign", ["count"] = antModal });
                if (elModal > 0)
                    warnings.Add(new JObject { ["type"] = "modal_open", ["framework"] = "ElementPlus", ["count"] = elModal });
                if (msDialog > 0)
                    warnings.Add(new JObject { ["type"] = "modal_open", ["framework"] = "FluentUI", ["count"] = msDialog });
                if (fxsPopup > 0)
                    warnings.Add(new JObject { ["type"] = "modal_open", ["framework"] = "FxDashboard", ["count"] = fxsPopup });

                if (warnings.Count > 0)
                    clue["warnings"] = warnings;

                /* 下拉框标签 */
                var dropdowns = new JArray();
                var fluentDropdownSource = msDropdownDetails ?? intuneMsDropdowns;
                if (fluentDropdownSource != null)
                {
                    foreach (var item in fluentDropdownSource.Take(5))
                    {
                        dropdowns.Add(new JObject
                        {
                            ["label"] = item["label"]?.ToString() ?? item["title"]?.ToString() ?? "",
                            ["value"] = item["current_value"]?.ToString() ?? "",
                            ["framework"] = "FluentUI"
                        });
                    }
                }
                var dropdownLabels = summary["dropdown_labels"] as JArray;
                if (dropdownLabels != null)
                {
                    foreach (var item in dropdownLabels.Take(5))
                    {
                        dropdowns.Add(new JObject
                        {
                            ["label"] = item["text"]?.ToString() ?? "",
                            ["value"] = "",
                            ["id"] = item["id"]?.ToString() ?? ""
                        });
                    }
                }
                if (dropdowns.Count > 0)
                    clue["dropdowns"] = dropdowns;

                /* 表格表头 */
                var tableHeaders = summary["table_headers"] as JArray;
                if (tableHeaders != null && tableHeaders.Count > 0)
                {
                    clue["tables"] = new JObject
                    {
                        ["present"] = true,
                        ["headers"] = new JArray(tableHeaders.Take(8).Select(h => new JValue(h.ToString())))
                    };
                }
                else if (intuneDetailsList != null && intuneDetailsList.Count > 0)
                {
                    var firstTable = intuneDetailsList[0];
                    clue["tables"] = new JObject
                    {
                        ["present"] = true,
                        ["headers"] = firstTable["headers"]?.ToString() ?? "",
                        ["framework"] = "FluentUI"
                    };
                }
                else
                {
                    clue["tables"] = new JObject { ["present"] = false };
                }

                return clue.HasValues ? clue.ToString(Formatting.None) : null;
            }
            catch
            {
                return null;
            }
        }

    }
}
