using System;
using System.Collections.Generic;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.Configuration;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    public class OrchestratorEngine : IDisposable
    {
        private readonly string _openAiBaseUrl;
        private readonly string _openAiApiKey;
        private readonly string _mcpBaseUrl;
        private readonly string _webApiBaseUrl;
        private readonly string _apiType;
        private readonly string _apiVersion;
        private readonly string _deploymentName;

        /* 双 MCP Server 配置 (对应 appsettings.json Orchestrator:MCP 节) */
        private readonly string _oneformaMcpEndpoint;
        private readonly string _playwrightMcpEndpoint;

        /* Spec: unify-harness-update-flow-and-promote-intenthint Task 8 —
         * _intentHintSource is retained for backward compatibility but is no
         * longer a meaningful feature flag. Spec Task 6 made IntentHintLoader
         * always operate in db mode (legacy_llm/legacy_file removed). The field
         * is assigned SourceDb in both constructors and is never read after
         * assignment — IsIntentHintDbSource uses _intentHintLoader.IsDbSource
         * (always true) instead. Kept here to minimize the surface change. */
        private readonly string _intentHintSource;
        private readonly IntentHintLoader _intentHintLoader;

        private readonly TestCaseBLL _testCaseBll = new();
        private readonly TestCaseRunHistoryEntityBLL _runHistoryBll = new();
        private readonly TestCaseCurrentRunningBLL _currentRunningBll = new();
        private readonly AgentAccountSecretService _agentService = new();
        private readonly EnvironmentService _envService = new();
        private readonly ExecutionTraceBLL _executionTraceBll = new();
        private readonly TestCaseRunResultBLL _runResultBll = new();
        private readonly DebugInfoBLL _debugBll = new();
        private SuiteBLL _suiteBll;

        /* P-Role-DeviceRoute: Role 级 Appium 设备路由配置（appium-device-routing-by-role-design §4.1）。
         * GetEntityByRoleId 只回 IsActive=1 且未软删行；空 RoleId / 无配置 / 停用 → null，
         * case 回落默认链（byte-identical）。 */
        private readonly TestCaseDeviceConfigBLL _deviceConfigBll = new();

        private CaseExecutionOrchestrator _orchestrator;

        /* 录制基础设施（由 TestCaseController 注入，enableRecording=true 时启用） */
        private RecordingWaiter _recordingWaiter;
        private RecordingCoordinator _recordingCoordinator;
        private bool _enableRecording = false;

        /// <summary>
        /// 注入录制基础设施。必须在 ExecuteAsync 前调用。
        /// 注意：InitOrchestrator 在构造函数里执行（此时 _enableRecording=false，不会注入录制）。
        /// 此方法在构造后执行，设置字段后需立即向已创建的 _orchestrator 补注入。
        /// </summary>
        public void SetRecordingInfrastructure(
            RecordingWaiter waiter,
            RecordingCoordinator coordinator,
            bool enableRecording = true)
        {
            _recordingWaiter = waiter;
            _recordingCoordinator = coordinator;
            _enableRecording = enableRecording && waiter != null && coordinator != null;

            /* 构造函数已创建 _orchestrator（但当时 _enableRecording=false 没注入录制）。
             * 此处补注入，确保 OrchestratorStepExecutor 能拿到 _recordingWaiter / _recordingCoordinator。 */
            if (_enableRecording && _orchestrator != null)
            {
                _orchestrator.SetRecordingInfrastructure(_recordingWaiter, _recordingCoordinator, _enableRecording);
            }
        }

        /// <summary>
        /// 从 IConfiguration 构造 (仅用于 DI 场景或独立启动)
        /// </summary>
        public OrchestratorEngine(IConfiguration configuration)
        {
            _openAiBaseUrl = configuration["Orchestrator:OpenAI:BaseUrl"]
                ?? "https://api.openai.com/v1";
            _openAiApiKey = configuration["Orchestrator:OpenAI:ApiKey"]
                ?? "";
            _apiType = configuration["Orchestrator:OpenAI:ApiType"]
                ?? "azure";
            _apiVersion = configuration["Orchestrator:OpenAI:ApiVersion"]
                ?? "2024-12-01-preview";
            _deploymentName = configuration["Orchestrator:OpenAI:DeploymentName"]
                ?? "gpt-4.1";
            _mcpBaseUrl = configuration["Orchestrator:MCP:BaseUrl"]
                ?? throw new InvalidOperationException("Orchestrator:MCP:BaseUrl is required");
            _webApiBaseUrl = configuration["Orchestrator:MCP:WebApiBaseUrl"]
                ?? "http://localhost:5001";

            /* 双 MCP Server 配置 */
            _oneformaMcpEndpoint = configuration["Orchestrator:MCP:OneFormaMcpEndpoint"];
            _playwrightMcpEndpoint = configuration["Orchestrator:MCP:PlaywrightMcpEndpoint"]
                ?? $"{_mcpBaseUrl.TrimEnd('/')}/api/mcp";

            /* Spec Task 6: IntentHintSource / IntentHintQualityCheck /
             * IntentHintFallbackOnLowQuality config keys removed. The loader
             * always operates in db mode (legacy_llm/legacy_file removed). */
            _intentHintSource = IntentHintLoader.SourceDb;
            _intentHintLoader = new IntentHintLoader(_intentHintSource);

            InitOrchestrator();
        }

        /// <summary>
        /// Parse a config string to bool with a default value. Mirrors
        /// IntentHintLoader.ParseBoolConfig so OrchestratorEngine(IConfiguration)
        /// can read the new IntentHintQualityCheck / IntentHintFallbackOnLowQuality
        /// keys without depending on the loader's private helper.
        /// </summary>
        private static bool ParseBoolConfig(string value, bool defaultValue)
        {
            if (string.IsNullOrWhiteSpace(value)) return defaultValue;
            if (string.Equals(value, "true", StringComparison.OrdinalIgnoreCase)) return true;
            if (string.Equals(value, "false", StringComparison.OrdinalIgnoreCase)) return false;
            if (string.Equals(value, "1", StringComparison.OrdinalIgnoreCase)) return true;
            if (string.Equals(value, "0", StringComparison.OrdinalIgnoreCase)) return false;
            return defaultValue;
        }

        /// <summary>
        /// 直接传参构造 (推荐，PostTestCaseToAIAgentJob 使用此构造函数)
        /// OpenAI 凭据从数据库 AIWorkFlowEntity 取，通过参数传入
        /// </summary>
        public OrchestratorEngine(
            string openAiBaseUrl,
            string openAiApiKey,
            string mcpBaseUrl,
            TestCaseBLL testCaseBll = null,
            TestCaseRunHistoryEntityBLL runHistoryBll = null,
            TestCaseCurrentRunningBLL currentRunningBll = null,
            AgentAccountSecretService agentService = null,
            EnvironmentService envService = null,
            ExecutionTraceBLL executionTraceBll = null,
            TestCaseRunResultBLL runResultBll = null,
            DebugInfoBLL debugBll = null,
            SuiteBLL suiteBll = null,
            string oneformaMcpEndpoint = null,
            string playwrightMcpEndpoint = null,
            string apiType = "azure",
            string apiVersion = "2024-12-01-preview",
            string deploymentName = "gpt-4.1",
            string webApiBaseUrl = null,
            /* Spec: unify-harness-update-flow-and-promote-intenthint Task 8 —
             * DEPRECATED & IGNORED. Retained for backward compatibility with
             * existing call sites (tests, Demo.cs). Spec Task 6 made the
             * IntentHintLoader always operate in db mode (legacy_llm/legacy_file
             * removed); the constructor body assigns SourceDb regardless of
             * this value. New callers should omit this parameter. */
            string intentHintSource = null,
            IntentHintLoader intentHintLoader = null)
        {
            _openAiBaseUrl = openAiBaseUrl;
            _openAiApiKey = openAiApiKey;
            _mcpBaseUrl = mcpBaseUrl;
            _webApiBaseUrl = webApiBaseUrl ?? "http://localhost:5001";
            _apiType = apiType ?? "azure";
            _apiVersion = apiVersion ?? "2024-12-01-preview";
            _deploymentName = deploymentName ?? "gpt-4.1";

            /* 双 MCP Server 配置 */
            _oneformaMcpEndpoint = oneformaMcpEndpoint;
            _playwrightMcpEndpoint = playwrightMcpEndpoint ?? $"{mcpBaseUrl.TrimEnd('/')}/api/mcp";

            _testCaseBll = testCaseBll ?? new TestCaseBLL();
            _runHistoryBll = runHistoryBll ?? new TestCaseRunHistoryEntityBLL();
            _currentRunningBll = currentRunningBll ?? new TestCaseCurrentRunningBLL();
            _agentService = agentService ?? new AgentAccountSecretService();
            _envService = envService ?? new EnvironmentService();
            _executionTraceBll = executionTraceBll ?? new ExecutionTraceBLL();
            _runResultBll = runResultBll ?? new TestCaseRunResultBLL();
            _debugBll = debugBll ?? new DebugInfoBLL();
            _suiteBll = suiteBll ?? new SuiteBLL();

            /* Spec Task 6: intentHintSource is ignored (loader always db). */
            _intentHintSource = string.IsNullOrWhiteSpace(intentHintSource)
                ? IntentHintLoader.SourceDb
                : intentHintSource;
            _intentHintLoader = intentHintLoader ?? new IntentHintLoader(_intentHintSource);

            InitOrchestrator();
        }

        /// <summary>
        /// Task 8: True when IntentHintSource feature flag is "db" (case-insensitive).
        /// When true, Run From Start skips the StandardizeViaOpenAiAsync LLM call
        /// and reads IntentHints from DB instead (applied in Phase1_ParseStandardizedStepsAsync).
        /// </summary>
        internal bool IsIntentHintDbSource => _intentHintLoader?.IsDbSource ?? false;

        private void InitOrchestrator()
        {
            if (_orchestrator == null)
            {
                _orchestrator = CreateOrchestrator();
                /* 注入录制基础设施（如果 TestCaseController 已设置） */
                if (_enableRecording && _recordingWaiter != null && _recordingCoordinator != null)
                {
                    _orchestrator.SetRecordingInfrastructure(_recordingWaiter, _recordingCoordinator, _enableRecording);
                }
            }
        }

        internal void SetOrchestrator(CaseExecutionOrchestrator orchestrator)
        {
            _orchestrator = orchestrator;
        }

        private CaseExecutionOrchestrator CreateOrchestrator()
        {
            /* 配置信息在 ExecuteOrchestrator 入口已记录，此处不重复 */
            return new CaseExecutionOrchestrator(
                _openAiBaseUrl, _openAiApiKey, _mcpBaseUrl,
                oneformaMcpEndpoint: _oneformaMcpEndpoint,
                playwrightMcpEndpoint: _playwrightMcpEndpoint,
                apiType: _apiType,
                apiVersion: _apiVersion,
                deploymentName: _deploymentName,
                webApiBaseUrl: _webApiBaseUrl,
                /* Task 8: pass IntentHintLoader so Phase1 can apply DB IntentHints
                 * when feature flag is "db". */
                intentHintLoader: _intentHintLoader);
        }

        /// <summary>
        /// 执行测试用例
        ///
        /// runMode 参数:
        ///   "standard" = Run Standard (已标准化步骤直接执行，Phase1 跳过 LLM)
        ///   "start"    = Run Start (先调 OpenAI 标准化，再执行)
        ///   "lock"     = Run Lock (从 DB 取锁定脚本直接执行，Phase1 跳过 LLM)
        /// </summary>
        public async Task<OrchestratorEngineResult> ExecuteAsync(
            long testCaseId,
            long suiteId,
            long environmentId = 0,
            string runMode = "standard",
            long existingRunHistoryId = 0,
            CancellationToken cancellationToken = default,
            bool runLockPreAcquired = false)
        {
            var result = new OrchestratorEngineResult
            {
                TestCaseId = testCaseId,
                SuiteId = suiteId,
                Success = false
            };

            var engineStartTime = DateTime.Now;
            LogHelper.Info(
                $"[Engine] ExecuteAsync 入口: TestCaseId={testCaseId}, SuiteId={suiteId}, " +
                $"EnvironmentId={environmentId}, RunMode={runMode}");

            TestCaseRunHistoryEntity runHistory = null;
            /* Task 5: Account Snapshot Protection — capture the agent account's
             * AccountName before the case runs. Concurrent cases may rename
             * AgentAccountSecret.AccountName (e.g., admin -> x); after the case
             * completes, the finally block restores it via B2 optimistic lock
             * (see RestoreAccountSnapshotAsync below). Null until agentSecret
             * is resolved (line ~402). */
            long snapshotAccountId = 0;
            string snapshotAccountName = null;
            try
            {
                var testCaseEntity = await _testCaseBll.GetEntity(testCaseId);
                if (testCaseEntity?.Data == null)
                {
                    result.ErrorMessage = $"TestCase not found: {testCaseId}";
                    LogHelper.Error($"[Engine] TestCase not found: TestCaseId={testCaseId}");
                    return result;
                }

                var tc = testCaseEntity.Data;

                if (existingRunHistoryId > 0)
                {
                    var existingEntity = await _runHistoryBll.GetEntity(existingRunHistoryId);
                    if (existingEntity?.Data != null)
                    {
                        runHistory = existingEntity.Data;

                        /* P-Fix-StopButtonGuidConsistency: do NOT regenerate RunGuid on reuse.
                         *
                         * Previous code (P-Fix-RunGuidAlwaysNew) regenerated RunGuid on every run
                         * to avoid RunResult records carrying a stale RunGuid. However, this created
                         * a critical bug: the Stop button became ineffective because three different
                         * RunGuids were in play simultaneously:
                         *   1. Frontend cached RunGuid (from CreateTestCaseStandardRun response)
                         *   2. CTS-registered RunGuid (from PostTestCaseToAIAgentJob L698, reads DB before engine runs)
                         *   3. Execution RunGuid (regenerated here at L247)
                         *
                         * When user clicks Stop, Cancel(runGuid) looks up CTS by the frontend's RunGuid,
                         * but CTS was registered with a different RunGuid → "no CTS found" → Stop fails.
                         *
                         * Fix: keep RunGuid stable. The original concern (RunResult RunGuid staleness)
                         * is now fully handled by LogicalRunGuid mechanism (per user spec):
                         *   - LogicalRunGuid = stable identity (created once, never changes)
                         *   - RunResult always written with both RunGuid + LogicalRunGuid
                         *   - API queries RunResult by LogicalRunGuid (not RunGuid)
                         *   - Locked step reuse uses LogicalRunGuid + TestSteps to locate history
                         *
                         * Evidence: 2026-07-23 runGuid=799f5b31 (frontend) vs cc05f362 (CTS) vs
                         * 9ed4bbae (execution) → 6 Stop clicks all returned "no CTS found".
                         *
                         * Side effect: RunHistory.RunGuid now stays stable across runs for the
                         * same TestCaseId+EnvironmentId+SuiteId tuple. This is acceptable because:
                         *   - RunHistory.Id (auto-increment PK) distinguishes run instances
                         *   - RunBatchGuid (regenerated below at L305 for new runs) distinguishes batches
                         *   - LogicalRunGuid is the stable identity for RunResult correlation
                         */
                        runHistory.RunResult = TestCaseRunResult.NotRun;
                        LogHelper.Info(
                            $"[Engine] Reusing RunHistory: Id={runHistory.Id}, " +
                            $"RunGuid={runHistory.RunGuid} (preserved for CTS consistency), " +
                            $"LogicalRunGuid={runHistory.LogicalRunGuid} (preserved), " +
                            $"TestCaseId={testCaseId}, RunMode={runMode}");

                        runHistory.RunStatus = TestCaseRunStatus.Running;
                        runHistory.StartRunTime = DateTime.Now;
                        runHistory.IsRunFromStart = runMode == "start";
                        runHistory.IsLockQuery = runMode == "lock";
                        /* Sync non-step fields from TestCaseEntity to prevent stale data.
                         * TestStepComplete is intentionally NOT synced here for Run Standard mode:
                         *   - Run Standard: TestCaseController.StandardizeTestStepsForRunStandardAsync
                         *     already generated standardized JSON (with intent_hint) and EnqueueService
                         *     wrote it to runHistory.TestStepComplete. Overwriting with tc.TestStepComplete
                         *     (raw, without intent_hint) would LOSE intent_hint, breaking EAD/HealRouter/
                         *     CapabilityLearned/VerifyIntentBuilder (all consume step.ParsedIntentHint).
                         *   - Run Start: standardization happens later in this method (L374-442),
                         *     so syncing tc.TestStepComplete here is safe (will be overwritten by
                         *     StandardizeViaOpenAiAsync result).
                         *   - Run Lock: uses locked scripts from DB, intent_hint not consumed. */
                        runHistory.TestCaseDetail = tc.TestCaseDetail;
                        runHistory.ExpectedResult = tc.ExpectedResult;
                        runHistory.Preconditions = tc.Preconditions;
                        if (runMode != "standard")
                        {
                            // TSC sync removed — TSC now lives on TestCaseEntity (Phase A migration)
                            runHistory.TestStepCompleteParameter = tc.TestStepCompleteParameter;
                        }
                        if (environmentId == 0 && runHistory.EnvironmentId > 0)
                        {
                            environmentId = runHistory.EnvironmentId;
                        }
                        await _runHistoryBll.SaveForm(runHistory);
                        LogHelper.Info(
                            $"[Engine] Reusing existing RunHistory: Id={runHistory.Id}, " +
                            $"RunGuid={runHistory.RunGuid}, TestCaseId={testCaseId}, RunMode={runMode}");
                    }
                    else
                    {
                        LogHelper.Warn(
                            $"[Engine] existingRunHistoryId={existingRunHistoryId} not found, " +
                            "will create new RunHistory");
                    }
                }

                if (environmentId == 0)
                {
                    environmentId = await ResolveEnvironmentId(testCaseId);
                }

                /* 无已有记录时，创建新 RunHistory */
                if (runHistory == null)
                {
                    runHistory = new TestCaseRunHistoryEntity
                    {
                        RunGuid = Guid.NewGuid().ToString(),
                        RunBatchGuid = Guid.NewGuid().ToString(),
                        TestCaseId = tc.Id ?? 0,
                        SuiteId = suiteId,
                        ProjectId = tc.ProjectId,
                        EnvironmentId = environmentId,
                        LibraryId = tc.LibraryId,
                        Module = tc.Module,
                        TestName = tc.TestName,
                        TestCaseDetail = tc.TestCaseDetail,
                        // Snapshot only — do not update after creation (Phase A migration)
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot
                        TestStepComplete = tc.TestStepComplete, // Snapshot only
#pragma warning restore CS0618
                        TestStepCompleteParameter = tc.TestStepCompleteParameter,
                        Priority = tc.Priority,
                        Status = tc.Status,
                        ExpectedResult = tc.ExpectedResult,
                        Preconditions = tc.Preconditions,
                        RoleId = tc.RoleId,
                        IsMonitor = true,
                        IsRunFromStart = runMode == "start",
                        IsLockQuery = runMode == "lock",
                        StartRunTime = DateTime.Now,
                        RunStatus = TestCaseRunStatus.Running,
                        RunResult = TestCaseRunResult.NotRun
                    };
                }

                var agentSecret = await _agentService.GetAgentAccountSecretByTestCaseRunHistoryEntity(runHistory);
                runHistory.AgentAccountId = agentSecret?.Id ?? 0;

                /* Task 5: Account Snapshot Protection — capture AccountName BEFORE
                 * the case runs. The finally block uses B2 optimistic lock to
                 * restore it if a concurrent/this case renamed the account. */
                if (agentSecret != null && agentSecret.Id.HasValue)
                {
                    snapshotAccountId = agentSecret.Id.Value;
                    snapshotAccountName = agentSecret.AccountName;
                    LogHelper.Info(
                        $"[Orchestrator-AccountSnapshot] action=snapshot " +
                        $"runGuid={runHistory.RunGuid} accountId={snapshotAccountId} " +
                        $"accountName={snapshotAccountName}");
                }

                // P-Enhance-AutoSelectAdmin (2026-08-21): Persist the auto-selected account
                // to TestCaseEntity.AccountId so subsequent runs use priority-2 (direct lookup)
                // instead of re-running the selection logic. Only persists when AccountId is
                // empty (first run) — does not overwrite user-set or previously-persisted values.
                if (agentSecret != null && agentSecret.Id.HasValue && tc.AccountId <= 0)
                {
                    try
                    {
                        await _testCaseBll.UpdateAccountIdFieldAsync(testCaseId, agentSecret.Id.Value);
                        LogHelper.Info(
                            $"[Engine] Auto-persisted AccountId={agentSecret.Id.Value} to TestCaseEntity " +
                            $"for TestCaseId={testCaseId} (was empty, selected via enhanced priority-3 logic)");
                    }
                    catch (Exception exPersist)
                    {
                        LogHelper.Warn(
                            $"[Engine] Failed to persist AccountId to TestCaseEntity " +
                            $"for TestCaseId={testCaseId}: {exPersist.Message}");
                    }
                }

                if (agentSecret == null)
                {
                    var envHint = environmentId > 0
                        ? $"EnvironmentId={environmentId}"
                        : "EnvironmentId not set (please specify environment in test case or suite)";
                    result.ErrorMessage = $"AgentAccountSecret not configured: {envHint}. Please add a login account for this environment in 'Environment & Account' settings";
                    await _runHistoryBll.SaveForm(runHistory);
                    result.RunGuid = runHistory.RunGuid;
                    await _executionTraceBll.WriteTraceAsync(
                        runHistory.RunGuid, suiteId, testCaseId,
                        "OrchestratorEngine", "Failed",
                        startTime: engineStartTime, endTime: DateTime.Now,
                        errorMessage: result.ErrorMessage);
                    try
                    {
                        await _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                        {
                            DebugInfoCollector.ExecutionFailed(
                                "AgentAccountSecret not configured",
                                testCaseId, tc.TestName ?? "",
                                null, null, null,
                                result.ErrorMessage)
                        }, runHistory.RunGuid);
                    }
                    catch (Exception dbgEx) { LogHelper.Error($"[Engine] DebugInfo save failed: {dbgEx.Message}"); }
                    await MarkRunFailed(runHistory, result.ErrorMessage);
                    return result;
                }

                await _runHistoryBll.SaveForm(runHistory);
                result.RunGuid = runHistory.RunGuid;

                var environment = await _envService.GetEntity(agentSecret.EnvironmentId.Value);
                if (environment == null)
                {
                    result.ErrorMessage = $"Environment record not found: EnvironmentId={agentSecret.EnvironmentId}. Please check 'Environment & Account' settings";
                    await _executionTraceBll.WriteTraceAsync(
                        runHistory.RunGuid, suiteId, testCaseId,
                        "OrchestratorEngine", "Failed",
                        startTime: engineStartTime, endTime: DateTime.Now,
                        errorMessage: result.ErrorMessage);
                    try
                    {
                        await _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                        {
                            DebugInfoCollector.ExecutionFailed(
                                "Environment record not found",
                                testCaseId, tc.TestName ?? "", null,
                                $"EnvironmentId={agentSecret.EnvironmentId}", null,
                                result.ErrorMessage)
                        }, runHistory.RunGuid);
                    }
                    catch (Exception dbgEx) { LogHelper.Error($"[Engine] DebugInfo save failed: {dbgEx.Message}"); }
                    await MarkRunFailed(runHistory, result.ErrorMessage);
                    return result;
                }

                /* --- Run Start: 调 OpenAI 直接标准化 (P1: 替代 Dify StandardTestCase 工作流) ---
                   Run Start 模式下始终调 OpenAI 重新标准化，不检查已有缓存 */
                /* P-Fix-PrebuildGate (2026-08-30): needsStandardization was gated on
                 * runMode=="start" only, so standard-mode batch runs executed
                 * import_prebuild TSC as-is. Evidence (2026-08-30 15:03 batch): 3/10
                 * boundary cases ran with source="import_prebuild" steps — natural-
                 * language actions + degenerate intent_hints ({"action":"click"} on a
                 * Fill step) → LLM fallback clicked with no target → SELECT_NO_EFFECT.
                 * A prebuild placeholder must be re-standardized (harness delegation
                 * at Task 15.2) regardless of run mode; on harness failure the case
                 * aborts with harness_not_run instead of executing garbage hints. */
                bool needsStandardization = ComputeNeedsStandardization(runMode, tc.TestStepComplete);

                /* Task 8 SubTask 8.1 (A1) + Task 15.1: When IntentHintSource=db,
                 * check the dirty flag (BaseModifyTime vs IntentHintObtainedAt).
                 *
                 * - FRESH case (BaseModifyTime <= IntentHintObtainedAt): skip the
                 *   LLM standardize call. IntentHint is read from DB IntentHints
                 *   column and applied to steps in Phase1_ParseStandardizedStepsAsync
                 *   via IntentHintLoader. TestStepComplete is taken as-is from
                 *   TestCaseEntity (already standardized by harness). This eliminates
                 *   redundant LLM calls for unchanged cases (the main 429 source).
                 *
                 * - STALE case (BaseModifyTime > IntentHintObtainedAt): the case was
                 *   edited after the last harness standardize → needs re-standardization.
                 *   Falls through to StandardizeViaOpenAiAsync below (LLM fallback).
                 *   TODO Task 15.2: Replace with TriggerHarnessStandardizeAsync
                 *   (delegate to harness standardize_resolver_only strategy).
                 *
                 * Why skip fresh cases: spec "完全去掉 LLM 解决 429 是鲁莽的" — but Run
                 * From Start's per-case LLM standardize is the main 429 source
                 * (2 case × 5 step = 10 calls / 60s = full LLM_RPM_QUOTA). When DB
                 * has IntentHints (populated by harness standardize stage) AND the
                 * case hasn't been edited since, the runtime LLM call is redundant.
                 * Spec: "Run From Start 不再'标准化'". */
                if (needsStandardization && IsIntentHintDbSource)
                {
                    var modifyTime = tc.BaseModifyTime ?? DateTime.MinValue;
                    var obtainedAt = tc.IntentHintObtainedAt ?? DateTime.MinValue;
                    bool isStale = modifyTime > obtainedAt;

                    /* P-Fix-StandardizerVersionGate (2026-09-11): the dirty flag
                     * above only covers case edits (BaseModifyTime). A
                     * standardizer GUARD upgrade never touches either timestamp,
                     * so stale-version hints (pre-toast-form, pre-menu-label
                     * guard, …) kept executing until an operator ran
                     * hint_refresh_sweep.py manually — the exe-3 checklist gap.
                     * A version-older stamp gets the SAME STALE treatment as an
                     * edited case: Task 15.2 harness delegation refreshes the
                     * hints (with the current guard set) before execution. */
                    if (!isStale && IntentHintLoader.IsHintVersionStale(tc.IntentHints))
                    {
                        isStale = true;
                        LogHelper.Info(
                            $"[Engine] P-Fix-StandardizerVersionGate: Case {testCaseId} hints " +
                            $"are older than standardizer v{IntentHintLoader.CurrentStandardizerVersion} " +
                            $"— needs re-standardization via harness delegation");
                    }

                    if (isStale)
                    {
                        /* Task 15.1: STALE — case was edited after last standardize.
                         * Don't clear needsStandardization; fall through to LLM/harness
                         * standardization below. TODO Task 15.2: delegate to harness. */
                        LogHelper.Info(
                            $"[Engine] Task 15.1: Case {testCaseId} is STALE (modified {modifyTime:O} > " +
                            $"obtained {obtainedAt:O}) — needs re-standardization via harness delegation");
                    }
                    else
                    {
                        /* Task 8 + 15.1: FRESH — DB IntentHints are up-to-date.
                         * Skip the LLM call and use DB IntentHints directly. */
                        LogHelper.Info(
                            $"[Engine] Task 8 + 15.1: IntentHintSource=db, case {testCaseId} is FRESH " +
                            $"(modified {modifyTime:O} <= obtained {obtainedAt:O}), skipping StandardizeViaOpenAiAsync " +
                            $"LLM call. Will read IntentHints from DB in Phase1.");

                        await _executionTraceBll.WriteTraceAsync(
                            runHistory.RunGuid, suiteId, testCaseId,
                            "OrchestratorEngine", "SkipStandardize",
                            startTime: engineStartTime, endTime: DateTime.Now,
                            outputSnapshot: JsonConvert.SerializeObject(new
                            {
                                intentHintSource = "db",
                                reason = "Task 8 + 15.1: DB IntentHints available and case is fresh, skipping runtime LLM standardize"
                            }));

                        /* Use TestCaseEntity.TestStepComplete as the source (already
                         * standardized by harness). Fall back to runHistory.TestCaseDetail
                         * when TestStepComplete is missing (legacy case). The IntentHint
                         * override happens later in Phase1_ParseStandardizedStepsAsync. */
                        if (!string.IsNullOrEmpty(tc.TestStepComplete))
                        {
                            /* Task 2.2: Check if TSC is a prebuild placeholder
                             * (source="import_prebuild"). Such TSC was built at
                             * import time without harness standardization and
                             * MUST be re-standardized before execution. */
                            if (IsTscPrebuildPlaceholder(tc.TestStepComplete))
                            {
                                LogHelper.Info(
                                    $"[Engine] Task 2.2: TestCaseEntity.TestStepComplete is import_prebuild " +
                                    $"placeholder for TestCaseId={testCaseId}. Keeping needsStandardization=true " +
                                    $"to trigger harness re-standardization.");
                                /* Keep needsStandardization=true — fall through to
                                 * harness delegation (Task 15.2) below. */
                            }
                            else
                            {
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                                runHistory.TestStepComplete = tc.TestStepComplete;
#pragma warning restore CS0618
                                await _runHistoryBll.SaveForm(runHistory);
                                /* Skip the LLM standardize block below by clearing the flag. */
                                needsStandardization = false;
                            }
                        }
                        else
                        {
                            /* P-Fix-HarnessTscGuard (Task 14.4, 2026-08-20):
                             * TestStepComplete is NULL — cannot skip standardization.
                             * Keep needsStandardization=true so harness delegation
                             * (Task 15.2) or LLM fallback runs to produce structured
                             * JSON from TestCaseDetail. Previously this block
                             * unconditionally set needsStandardization=false, causing
                             * "not standardized JSON" error downstream. */
                            LogHelper.Warn(
                                $"[Engine] Task 8: TestCaseEntity.TestStepComplete is empty for " +
                                $"TestCaseId={testCaseId}. Keeping needsStandardization=true to " +
                                $"trigger harness/LLM standardization from TestCaseDetail.");
                        }
                    }
                }

                /* P-Fix-StandardizerVersionGateBatch (2026-09-11): standard-mode
                 * batch reruns previously had NO staleness gate at all — the
                 * block above only evaluates for runMode=="start" / prebuild
                 * TSC, so version-stale hints (guard upgrade) and edited cases
                 * executed their DB hints silently (the rerun counterpart of
                 * the exe-3 gap; E2E evidence: 08:14 batch ran v1-stamped hints
                 * 5/5 green with zero refresh). Route STALE standard-mode cases
                 * through the same Task 15.2 harness delegation: the per-case
                 * cost is paid only by stale cases, and every refresh makes the
                 * case FRESH again (self-healing). FRESH cases keep the Task 8
                 * skip-LLM fast path — zero behavior change. */
                if (!needsStandardization && IsIntentHintDbSource
                    && !string.IsNullOrEmpty(tc.TestStepComplete)
                    && !IsTscPrebuildPlaceholder(tc.TestStepComplete))
                {
                    var stdModifyTime = tc.BaseModifyTime ?? DateTime.MinValue;
                    var stdObtainedAt = tc.IntentHintObtainedAt ?? DateTime.MinValue;
                    bool stdStale = stdModifyTime > stdObtainedAt
                        || IntentHintLoader.IsHintVersionStale(tc.IntentHints);
                    if (stdStale)
                    {
                        needsStandardization = true;
                        LogHelper.Info(
                            $"[Engine] P-Fix-StandardizerVersionGateBatch: Case {testCaseId} is STALE " +
                            $"in standard mode (modified {stdModifyTime:O}, obtained {stdObtainedAt:O}) " +
                            $"— delegating to harness refresh (Task 15.2) before execution");
                    }
                }

                /* Task 15.2: Delegate standardization to the harness pipeline when
                 * the case is STALE (needsStandardization=true) AND in DB IntentHint
                 * mode. The harness uses the same
                 * 01-StandardizeTestSteps-System.txt prompt + project knowledge
                 * injection, replacing the runtime StandardizeViaOpenAiAsync LLM
                 * call. On harness failure, falls back to the runtime LLM call.
                 *
                 * IMPORTANT: Only delegate when needsStandardization=true (STALE).
                 * FRESH cases already set needsStandardization=false above and
                 * should NOT trigger harness delegation. */
                /* Android execution is owned by the full-case Copilot session.
                 * That session receives TestCaseDetail as its complete instruction
                 * set; the runner can bootstrap a single handoff step when a legacy
                 * or imported case has numbered instructions but no standardized TSC.
                 * Do not let a separate standardizer block that mobile handoff.
                 * Web and non-Copilot paths keep the strict gate. */
                if (needsStandardization && CanUseCopilotMobileCaseInstructions(tc))
                {
                    needsStandardization = false;
                    var decodedMobileTsc = SecurityHelper.IsBase64String(tc.TestStepComplete)
                        ? SecurityHelper.Base64Decoded(tc.TestStepComplete)
                        : tc.TestStepComplete;
                    var mobileTscSteps = OrchestratorStepParser.ParseStandardizedSteps(
                        decodedMobileTsc, stripLockedScript: true);
                    var mobileInstructionCount = CountNumberedMobileInstructions(tc.TestCaseDetail);
                    LogHelper.Warn(
                        $"[Engine] Copilot mobile full-case route for TestCaseId={testCaseId}: " +
                        $"skipping IntentHint standardization gate; numbered source instructions " +
                        $"are available (instructionCount={mobileInstructionCount}, " +
                        $"structuredSteps={mobileTscSteps.Count}, " +
                        $"intentHintsPresent={!string.IsNullOrWhiteSpace(tc.IntentHints)}).");
                    await _executionTraceBll.WriteTraceAsync(
                        runHistory.RunGuid, suiteId, testCaseId,
                        "CopilotMobileCaseRoute", "Success",
                        startTime: engineStartTime, endTime: DateTime.Now,
                        outputSnapshot: JsonConvert.SerializeObject(new
                        {
                            executionOwner = "copilot_mobile_full_case",
                            instructionSource = "TestCaseDetail",
                            numberedInstructionCount = mobileInstructionCount,
                            structuredStepCount = mobileTscSteps.Count,
                            intentHintsPresent = !string.IsNullOrWhiteSpace(tc.IntentHints),
                            bootstrapStepRequired = mobileTscSteps.Count == 0,
                            reason = "The Copilot mobile session receives the complete numbered case instructions and selects MCP actions."
                        }));
                }

                bool harnessSuccess = false;
                if (needsStandardization && IsIntentHintDbSource)
                {
                    harnessSuccess = await TriggerHarnessStandardizeAsync(
                        runHistory, testCaseId, runHistory.RunGuid);

                    if (harnessSuccess)
                    {
                        /* Harness already standardized — skip runtime LLM call. */
                        needsStandardization = false;
                    }
                }

                if (needsStandardization)
                {
                    /* Spec Task 7.2: ENABLE_RUNTIME_LLM_FALLBACK env var check removed.
                     * The entire legacy LLM fallback path (StandardizeViaOpenAiAsync) has
                     * been removed. When needsStandardization is true after harness
                     * delegation, return harness_not_run error directly. Per spec Phase 1:
                     * harness stage MUST generate TestStepComplete before execution.
                     *
                     * The runtime no longer falls back to LLM standardize — cases must be
                     * harnessed first. DNA reinjection from TSC (SubTask 7.3) is also
                     * removed since this entire path is gone. */
                    result.ErrorMessage = "harness_not_run: TestStepComplete is empty or not standardized. Run harness standardize first. (Runtime LLM standardize removed per Spec Task 7.2)";
                    LogHelper.Warn(
                        $"[Engine] Task 7.2: Execution aborted — harness_not_run for TestCaseId={testCaseId}. " +
                        $"needsStandardization=true, harnessSuccess={harnessSuccess}. " +
                        $"TSC is empty or import_prebuild placeholder. Runtime LLM fallback removed.");
                    await _executionTraceBll.WriteTraceAsync(
                        runHistory.RunGuid, suiteId, testCaseId,
                        "OrchestratorEngine", "Failed",
                        startTime: engineStartTime, endTime: DateTime.Now,
                        errorMessage: result.ErrorMessage);
                    await MarkRunFailed(runHistory, result.ErrorMessage);
                    return result;
                }
                else
                {
                    /* P-Fix-DnaReinject-RunStandard: Run Standard mode also needs DNA field
                     * reinjection. The controller's StandardizeTestStepsForRunStandardAsync
                     * regenerates intent_hint but loses dna_id/dna_params. Restore them from
                     * TestCaseEntity.TestStepComplete (which has DNA fields from case_importer). */
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                    var reinjected = ReinjectDnaFields(runHistory.TestStepComplete, tc.TestStepComplete);
                    if (reinjected != runHistory.TestStepComplete)
                    {
                        runHistory.TestStepComplete = reinjected;
#pragma warning restore CS0618
                        LogHelper.Info(
                            $"[Engine] Run Standard DNA reinject: TestCaseId={testCaseId}, " +
                            $"DNA fields restored from TestCaseEntity");

                        // Also persist reinjected TSC to TestCase (Phase A migration)
                        try
                        {
                            await _testCaseBll.UpdateTestStepCompleteFieldAsync(testCaseId, reinjected);
                        }
                        catch (Exception exReinject)
                        {
                            LogHelper.Warn($"[Engine] Failed to persist reinjected TSC to TestCase for TestCaseId={testCaseId}: {exReinject.Message}");
                        }
                    }
                }

                var userCredentials = new
                {
                    url = environment.TargetServerURL,
                    homePageUrl = environment.HomePageURL,
                    name = agentSecret.AccountName,
                    password = agentSecret.Secret,
                    extensionSecret = agentSecret.ExtensionSecret,
                    environmentId = runHistory.EnvironmentId,
                    projectId = runHistory.ProjectId
                };

                /* --- 查询上次失败信息 (与 Dify AIGeneratePlaywright 的 previousFailure 对齐) ---
                   从 TestCaseRunHistory 获取同 TestCaseId 的最近一次失败记录，
                   传入 LLM 生成脚本时作为参考，避免重复相同失败原因 */
                string previousFailureSummary = "";
                string previousFailurePhase = "";
                string previousFailureDetails = "";
                string previousFailedSteps = "";

                try
                {
                    /* P-Fix-TripleQuery: Query previous failure by (TestCaseId, EnvironmentId, SuiteId)
                     * triple — NOT by TestCaseId alone. The old GetLatestByTestCaseId could return
                     * a failure from a different suite/environment, polluting LLM reference context
                     * with irrelevant failure info. Fix: query same suite/env RunHistory records,
                     * exclude the current run, pick the latest failure. */
                    var sameSuiteHistories = await _runHistoryBll.GetList(
                        new TestCaseRunHistoryParam
                        {
                            TestCaseId = testCaseId,
                            EnvironmentId = environmentId,
                            SuiteId = suiteId
                        });
                    var lastFailed = sameSuiteHistories?.Data
                        ?.Where(h => h.RunResult == TestCaseRunResult.Failure
                                     && (runHistory == null || h.Id != runHistory.Id))
                        .OrderByDescending(h => h.BaseModifyTime)
                        .FirstOrDefault();
                    if (lastFailed != null)
                    {
                        var h = lastFailed;
                        previousFailureSummary = h.IssueSummary ?? "";
                        previousFailurePhase = h.TestPhase ?? "";
                        previousFailureDetails = h.ActualResult ?? "";
                        previousFailedSteps = h.ActualResult ?? "";

                        LogHelper.Info(
                        $"[Engine] Previous failure info retrieved: TestCaseId={testCaseId}, EnvId={environmentId}, SuiteId={suiteId}, " +
                        $"summary={previousFailureSummary?.Substring(0, Math.Min(50, previousFailureSummary?.Length ?? 0))}");
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[Engine] Failed to retrieve previous failure info (non-fatal): {ex.Message}");
                }

                // Reload tc to pick up any harness-produced TSC updates (Phase A migration)
                var refreshedTcForDispatch = await _testCaseBll.GetEntity(testCaseId);
                if (refreshedTcForDispatch?.Data != null)
                {
                    tc = refreshedTcForDispatch.Data;
                }

                /* P-Appium-PlatformRoute: derive MCP routing platform from harness case markers
                 * (zero DB column additions per adapt-appium-to-harness spec).
                 * Priority: TSC JSON top-level "platform" ("web"/"app"/"android"/"ios")
                 *           > StartUrl "app://" prefix > 0 (Web/Playwright). */
                int projectPlatform = ResolveTestPlatform(tc);

                /* P-Role-DeviceRoute: 组装 deviceProfile（§4.1，与 userCredentials 同 case 粒度，
                 * 每 case 查一次非每步）。仅 App 平台（platform>0）查询 — Web case 零 DB 查询、
                 * inputs 零新键（永不注入）。无 RoleId / 无配置 / 停用 → null（缺省链场景①②）。 */
                object deviceProfile = projectPlatform > 0
                    ? await BuildDeviceProfileAsync(tc)
                    : null;

                var inputs = new Dictionary<string, string>
                {
                    ["runGuid"] = runHistory.RunGuid,
                    ["module"] = SanitizeText(runHistory.Module),
                    ["testCase"] = SanitizeText(runHistory.TestName),
                    ["userCredentials"] = SecurityHelper.Base64Encoded(
                        JsonConvert.SerializeObject(userCredentials)),
                    ["isMonitor"] = "1",
                    // Read TSC from TestCase (Phase A migration)
                    ["testStepComplete"] = tc.TestStepComplete ?? "",
                    ["environmentId"] = runHistory.EnvironmentId.ToString(),
                    ["testCaseId"] = runHistory.TestCaseId.ToString(),
                    ["requiresLogin"] = (tc.RequiresLogin ?? true).ToString().ToLower(),
                    /* 运行模式: standard/start/lock，Orchestrator 据此决定 Phase1 路由 */
                    ["runMode"] = runMode,
                    /* 上次失败参考 (与 Dify AIGeneratePlaywright 对齐) */
                    ["previousFailureSummary"] = previousFailureSummary,
                    ["previousFailurePhase"] = previousFailurePhase,
                    ["previousFailureDetails"] = previousFailureDetails,
                    ["previousFailedSteps"] = previousFailedSteps,
                    /* Platform 透传: 0=Web/Playwright, 1=Android/Appium, 2=iOS/Appium.
                       Python MCP server 据此路由到对应平台工具 (single-MCP-endpoint internal routing). */
                    ["platform"] = ((int)projectPlatform).ToString()
                };

                /* P-Role-DeviceRoute: deviceProfile 与 userCredentials 同款 base64(JSON) 载体
                 * （camelCase，§4.2）。StepExecutor 注入 intent 时经 MapToWireFormat 一次性转
                 * snake_case 线格式；无 profile → 不加键，inputs 逐字节不变。 */
                if (deviceProfile != null)
                {
                    inputs["deviceProfile"] = SecurityHelper.Base64Encoded(
                        JsonConvert.SerializeObject(deviceProfile));
                }

                /* P-Fix-LockForward: the dispatcher (DirectRun / AutoJob) acquired the
                 * per-case run lock at its DECISION point (reservation-at-dispatch).
                 * Tell ExecuteCaseAsync to ADOPT that reservation instead of calling
                 * TryAcquireRunLock again — a second acquire would fail against our
                 * own reservation and abort the execution. */
                if (runLockPreAcquired)
                {
                    inputs["_runLockPreAcquired"] = "1";
                }

                /* 视频录制开关: 复用 Suite.DebugMode (0=正常, 1=调试)
                   DebugMode=1 时启用 Playwright 视频录制，便于失败回溯 */
                try
                {
                    if (suiteId > 0)
                    {
                        var suiteEntity = await _suiteBll.GetEntity(suiteId);
                        if (suiteEntity?.Data != null)
                        {
                            inputs["debugMode"] = suiteEntity.Data.DebugMode.ToString();
                            LogHelper.Info(
                                $"[Engine] Suite DebugMode retrieved: SuiteId={suiteId}, DebugMode={suiteEntity.Data.DebugMode}");
                        }
                    }
                }
                catch (Exception suiteEx)
                {
                    LogHelper.Warn($"[Engine] Failed to retrieve Suite DebugMode (non-fatal, default to 0): {suiteEx.Message}");
                }
                if (!inputs.ContainsKey("debugMode"))
                {
                    inputs["debugMode"] = "0";
                }

                /* P4 (Post-Standardization Step Validation): Validate standardized steps
                 * against the site's page registry and EAD before script generation.
                 * Invalid steps (e.g., navigate to a page name that doesn't exist in the
                 * site registry) are SKIPPED — the case continues with remaining valid steps.
                 * This prevents downstream steps from timing out due to mismatched page names.
                 * Evidence: standardization accepts "Navigate to McpTestSuite page" but the
                 * actual page is "Test Case Library" — no validation against real UI. */
                try
                {
                    // Read TSC from TestCase (Phase A migration)
                    var tscForValidation = inputs.GetValueOrDefault("testStepComplete", "");
                    if (!string.IsNullOrEmpty(tscForValidation))
                    {
                        var decodedForValidation = SecurityHelper.IsBase64String(tscForValidation)
                            ? SecurityHelper.Base64Decoded(tscForValidation)
                            : tscForValidation;
                        var stepsForValidation = OrchestratorStepParser.ParseStandardizedSteps(decodedForValidation);
                        if (stepsForValidation.Count > 0)
                        {
                            var stepValidator = new StepValidator();
                            var validationResults = await stepValidator.ValidateStepsAsync(
                                stepsForValidation, tc.ProjectId);
                            var invalidSteps = validationResults.Where(r => !r.IsValid).ToList();
                            if (invalidSteps.Count > 0)
                            {
                                var invalidStepNos = invalidSteps.Select(r => r.StepNo).ToHashSet();
                                foreach (var invalid in invalidSteps)
                                {
                                    LogHelper.Warn(
                                        $"[StepValidator] TestCaseId={testCaseId}, Step {invalid.StepNo} " +
                                        $"invalid: {invalid.Suggestion} — skipping step");
                                }
                                var updatedJson = StepValidator.RemoveInvalidStepsFromJson(
                                    decodedForValidation, invalidStepNos);
                                var reencoded = SecurityHelper.IsBase64String(tscForValidation)
                                    ? SecurityHelper.Base64Encoded(updatedJson)
                                    : updatedJson;
                                inputs["testStepComplete"] = reencoded;
                                // Write to TestCase.TSC (Phase A migration) — not RunHistory
                                await _testCaseBll.UpdateTestStepCompleteFieldAsync(testCaseId, reencoded);
                                LogHelper.Info(
                                    $"[StepValidator] TestCaseId={testCaseId}: Removed {invalidSteps.Count} " +
                                    $"invalid step(s). Remaining: {stepsForValidation.Count - invalidSteps.Count} steps.");
                            }
                        }
                    }
                }
                catch (Exception valEx)
                {
                    LogHelper.Warn(
                        $"[StepValidator] TestCaseId={testCaseId}, validation failed (non-fatal): {valEx.Message}");
                }

                /* CurrentRunning: 先查再写，避免 Controller 预写后重复插入 */
                var existingRunning = await _currentRunningBll.GetList(
                    new TestCaseCurrentRunningListParam
                    {
                        TestCaseId = testCaseId,
                        EnvironmentId = runHistory.EnvironmentId
                    });
                if (existingRunning?.Data == null || !existingRunning.Data.Any())
                {
                    await _currentRunningBll.SaveForm(new TestCaseCurrentRunningEntity
                    {
                        TestCaseId = testCaseId,
                        EnvironmentId = runHistory.EnvironmentId,
                        RunGuid = runHistory.RunGuid,
                        ProjectId = runHistory.ProjectId,
                        SuiteId = suiteId
                    });
                }

                await _executionTraceBll.WriteTraceAsync(
                    runHistory.RunGuid, suiteId, testCaseId,
                    "OrchestratorEngine", "Dispatch",
                    startTime: DateTime.Now, endTime: DateTime.Now,
                    outputSnapshot: JsonConvert.SerializeObject(new
                    {
                        testCaseId, suiteId, environmentId, runMode,
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                        hasTestStepComplete = !string.IsNullOrEmpty(runHistory.TestStepComplete)
#pragma warning restore CS0618
                    }));

                inputs["_preloadedTestCaseJson"] = JsonConvert.SerializeObject(tc);
                inputs["_preloadedRunHistoryJson"] = JsonConvert.SerializeObject(runHistory);

                var caseResult = await _orchestrator.ExecuteCaseAsync(inputs, tc.ProjectId, cancellationToken);

                result.Success = caseResult.IsSuccess;
                result.TotalSteps = caseResult.TotalSteps;
                result.PassedSteps = caseResult.PassedSteps;
                result.FailedSteps = caseResult.FailedSteps;
                result.SkippedSteps = caseResult.SkippedSteps;
                result.RunHistoryId = runHistory.Id ?? 0;
                if (!caseResult.IsSuccess)
                {
                    result.ErrorMessage = string.IsNullOrEmpty(caseResult.ErrorMessage)
                        ? $"Test case execution: {caseResult.PassedSteps}/{caseResult.TotalSteps} steps passed, " +
                          $"{caseResult.FailedSteps} failed, {caseResult.SkippedSteps} skipped"
                        : caseResult.ErrorMessage;
                }

                /* 出口 trace: 记录整个 ExecuteAsync 耗时 */
                await _executionTraceBll.WriteTraceAsync(
                    runHistory.RunGuid, suiteId, testCaseId,
                    "OrchestratorEngine", "Completed",
                    startTime: engineStartTime, endTime: DateTime.Now,
                    outputSnapshot: JsonConvert.SerializeObject(new
                    {
                        runMode,
                        runHistoryId = result.RunHistoryId,
                        durationMs = (DateTime.Now - engineStartTime).TotalMilliseconds,
                        caseResult.TotalSteps,
                        caseResult.PassedSteps,
                        caseResult.FailedSteps,
                        caseResult.SkippedSteps,
                        caseResult.IsSuccess
                    }));
            }
            catch (OperationCanceledException)
            {
                result.ErrorMessage = "Execution cancelled";
                if (runHistory != null)
                {
                    result.RunGuid = runHistory.RunGuid;
                    await _executionTraceBll.WriteTraceAsync(
                        runHistory.RunGuid, suiteId, testCaseId,
                        "OrchestratorEngine", "Cancelled",
                        startTime: engineStartTime, endTime: DateTime.Now,
                        errorMessage: result.ErrorMessage);
                    await MarkRunFailed(runHistory, result.ErrorMessage);
                }
            }
            catch (Exception ex)
            {
                result.ErrorMessage = ex.Message;
                LogHelper.Error($"[Engine] testCaseId={testCaseId}, execution failed: {ex.Message}");
                if (runHistory != null)
                {
                    result.RunGuid = runHistory.RunGuid;
                    await _executionTraceBll.WriteTraceAsync(
                        runHistory.RunGuid, suiteId, testCaseId,
                        "OrchestratorEngine", "Failed",
                        startTime: engineStartTime, endTime: DateTime.Now,
                        errorMessage: ex.Message);
                    try
                    {
                        await _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                        {
                            DebugInfoCollector.System(
                                ex,
                                context: "OrchestratorEngine unhandled exception",
                                testCaseId: testCaseId,
                                suggestion: "Check orchestrator logs for root cause")
                        }, runHistory.RunGuid);
                    }
                    catch { }
                    await MarkRunFailed(runHistory, result.ErrorMessage);
                }
            }
            finally
            {
                /* Task 5: Account Snapshot Protection — after the case completes
                 * (success, cancel, or failure), check whether AgentAccountSecret
                 * .AccountName was changed from the snapshot value captured
                 * before the case ran. If changed, restore using B2 optimistic
                 * lock. If the optimistic lock detects a concurrent modification
                 * (affected_rows == 0), log skip_restore and do NOT retry —
                 * the concurrent case's legitimate change must not be overwritten.
                 *
                 * Wrapped in its own try/catch so a restore failure can never
                 * mask the original case result or escape the finally block. */
                if (snapshotAccountId > 0 && !string.IsNullOrEmpty(snapshotAccountName))
                {
                    string runGuidForLog = runHistory?.RunGuid ?? "";
                    try
                    {
                        await RestoreAccountSnapshotAsync(
                            snapshotAccountId, snapshotAccountName, runGuidForLog);
                    }
                    catch (Exception snapEx)
                    {
                        LogHelper.Warn(
                            $"[Orchestrator-AccountSnapshot] action=restore_error " +
                            $"runGuid={runGuidForLog} accountId={snapshotAccountId} " +
                            $"error={snapEx.Message}");
                    }
                }
            }

            return result;
        }

        /// <summary>
        /// Task 5: Account Snapshot Protection — restore AgentAccountSecret.AccountName
        /// to its pre-case snapshot value using B2 optimistic lock.
        ///
        /// Re-reads the current AccountName, compares with the snapshot, and if they
        /// differ issues ``UPDATE AgentAccountSecret SET AccountName=@snapshot WHERE
        /// Id=@id AND AccountName=@current``. If affected_rows == 0 the row was
        /// modified concurrently between the SELECT and UPDATE → log skip_restore
        /// and do NOT retry (avoid overwriting the concurrent case's change).
        /// </summary>
        private async Task RestoreAccountSnapshotAsync(
            long accountId, string snapshotName, string runGuid)
        {
            // Re-read the current AccountName right before the UPDATE so the
            // optimistic-lock window is as short as possible.
            var current = await _agentService.GetEntity(accountId);
            if (current == null)
            {
                LogHelper.Warn(
                    $"[Orchestrator-AccountSnapshot] action=skip_restore " +
                    $"reason=row_missing runGuid={runGuid} accountId={accountId}");
                return;
            }
            string currentName = current.AccountName ?? "";
            if (currentName == snapshotName)
            {
                // Unchanged since snapshot — nothing to restore.
                return;
            }
            int affected = await _agentService.RestoreAccountNameOptimisticAsync(
                accountId, snapshotName, currentName);
            if (affected == 0)
            {
                // B2 optimistic lock detected a concurrent modification between
                // the GetEntity above and the UPDATE. Skip to avoid clobbering
                // the other case's legitimate change.
                LogHelper.Warn(
                    $"[Orchestrator-AccountSnapshot] action=skip_restore " +
                    $"reason=concurrent_modification runGuid={runGuid} " +
                    $"accountId={accountId} snapshot={snapshotName} " +
                    $"current={currentName}");
            }
            else
            {
                LogHelper.Info(
                    $"[Orchestrator-AccountSnapshot] action=restore " +
                    $"runGuid={runGuid} accountId={accountId} " +
                    $"accountName={currentName}->{snapshotName}");
            }
        }

        private async Task MarkRunFailed(TestCaseRunHistoryEntity runHistory, string error)
        {
            try
            {
                runHistory.RunStatus = TestCaseRunStatus.Finished;
                runHistory.RunResult = TestCaseRunResult.Failure;
                runHistory.EndRunTime = DateTime.Now;
                runHistory.PostResult = error;

                await _runHistoryBll.SaveForm(runHistory);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[Engine] MarkRunFailed error: {ex.Message}");
            }
        }

        private async Task<long> ResolveEnvironmentId(long testCaseId)
        {
            var param = new TestCaseRunHistoryParam
            {
                TestCaseId = testCaseId
            };
            var pageResult = await _runHistoryBll.GetPageList(param, new Pagination { PageSize = 1 });
            if (pageResult?.Data?.Count > 0)
            {
                return pageResult.Data[0].EnvironmentId;
            }
            return 0;
        }

        private static string SanitizeText(string text)
        {
            return string.IsNullOrEmpty(text) ? string.Empty
                : System.Text.RegularExpressions.Regex.Replace(text, "[\"\\\\]", "");
        }

        /// <summary>P-Appium-PlatformRoute: 0=Web/Playwright, 1=Android/Appium, 2=iOS/Appium.
        /// Mirrors Python is_app_case() dual detection: TSC JSON top-level "platform" field
        /// first, StartUrl "app://" prefix fallback. Unknown/absent → 0 (Web). Never throws.
        /// P-Platform-Persist: 逻辑已收敛至 TestPlatformHelper.ResolveFromEntity（API 注入与
        /// 各 TSC 重写点共用同一套 platform 语义），此处保留薄委托以免改动调用点。</summary>
        private static int ResolveTestPlatform(TestCaseEntity tc)
        {
            return TestPlatformHelper.ResolveFromEntity(tc);
        }

        private static bool CanUseCopilotMobileCaseInstructions(TestCaseEntity tc)
        {
            if (tc == null
                || ResolveTestPlatform(tc) != 1
                || string.IsNullOrWhiteSpace(tc.TestCaseDetail))
            {
                return false;
            }

            return CountNumberedMobileInstructions(tc.TestCaseDetail) > 0;
        }

        private static int CountNumberedMobileInstructions(string instructions)
        {
            if (string.IsNullOrWhiteSpace(instructions)) return 0;
            return Regex.Matches(instructions, @"(?m)^\s*\d+[.)]\s+\S").Count;
        }

        /// <summary>
        /// P-Role-DeviceRoute: 按 case.RoleId 查 Role 级设备路由配置并组装 deviceProfile
        /// （appium-device-routing-by-role-design §4.1）。缺省链场景①②：
        /// RoleId 空 / 无配置 / 停用 → null（调用方不注入 inputs["deviceProfile"]）。
        /// </summary>
        private async Task<object> BuildDeviceProfileAsync(TestCaseEntity tc)
        {
            if (string.IsNullOrWhiteSpace(tc?.RoleId)) return null;          // 缺省链场景①
            var cfg = await _deviceConfigBll.GetEntityByRoleId(tc.RoleId.Trim());
            if (cfg == null || !cfg.IsActive) return null;                   // 缺省链场景②
            return BuildDeviceProfile(tc, cfg);
        }

        /// <summary>
        /// deviceProfile 组装纯函数（§4.1）：camelCase 形态，注入 intent 前经
        /// OrchestratorStepExecutor.MapToWireFormat 转 snake_case 线格式（§4.2 契约映射）。
        /// app 包覆盖优先级（§6 矩阵）：case 级 StartUrl app://&lt;pkg&gt; &gt; Role 级 DefaultAppPackage。
        /// 任一入参为 null → null。永不抛出。
        /// </summary>
        internal static object BuildDeviceProfile(TestCaseEntity tc, TestCaseDeviceConfigEntity cfg)
        {
            if (tc == null || cfg == null) return null;
            return new
            {
                serverUrl = cfg.AppiumServerUrl,
                udid = cfg.DeviceUdid,                        // 可空 → Python 侧 "auto"
                deviceName = cfg.DeviceName,
                platformVersion = cfg.PlatformVersion,
                appPackage = ExtractStartUrlAppPackage(tc) ?? cfg.DefaultAppPackage,
                extraCapabilities = cfg.ExtraCapabilitiesJson // JSON object 原文（可空）
            };
        }

        /// <summary>
        /// case 级 app 包覆盖提取（§4.1）：StartUrl 以 "app://" 开头 → 取其后为包名。
        /// 前缀判定语义与 TestPlatformHelper.ResolveFromEntity 的 StartUrl 兜底通道一致
        /// （OrdinalIgnoreCase），包名大小写按 URL 实际值保留。非 app:// / 空包名 → null。
        /// </summary>
        internal static string ExtractStartUrlAppPackage(TestCaseEntity tc)
        {
            var startUrl = tc?.StartUrl;
            if (string.IsNullOrEmpty(startUrl)
                || !startUrl.StartsWith("app://", StringComparison.OrdinalIgnoreCase))
            {
                return null;
            }
            var pkg = startUrl.Substring("app://".Length).Trim();
            return pkg.Length == 0 ? null : pkg;
        }

        /// <summary>
        /// Run Start 标准化 - 调 OpenAI 直接标准化 (P1: 替代 Dify StandardTestCase 工作流)
        ///
        /// 架构决策 (2026-06-19): 移除 Dify 调用，改用 OpenAI 直接标准化。
        /// 原因: Dify 的"结构化处理"会丢失原始元素描述符（如 'plus-circle' icon button → 'Create Translation Task' button），
        ///       导致运行时图标按钮误点击。新方案只做语言强制 + 期望结果拆分，保留原始描述符。
        ///
        /// 流程:
        ///   1. 组装原始 NL 输入 (testSteps + expectResult + precondition)
        ///   2. 调 OrchestratorOpenAiService.StandardizeTestSteps (使用 01-StandardizeTestSteps-System.txt prompt)
        ///   3. Base64 编码 → 写入 runHistory.TestStepComplete
        /// </summary>
        /// <summary>
        /// P-Fix-DnaReinject: Reinject dna_id/dna_params/fallback_ead_alias into
        /// standardized output. OpenAI standardization regenerates intent_hint from
        /// scratch based on action text and does NOT emit dna_id/dna_params (the
        /// standardize prompt 01-StandardizeTestSteps-System.txt does not document
        /// these fields). This method is the ONLY mechanism that restores dna_id
        /// for project_selector after standardization.
        /// </summary>
        /* P-Fix-DnaReinject-ActionMatch: ReinjectDnaFields uses ACTION TEXT pattern
         * matching to restore dna_id/dna_params that OpenAI standardization drops.
         *
         * Spec: dna-handshake-rescope-and-cascade-discovery
         *
         * DNA scope contracted from 8 patterns to 1 pattern (project_selector Step 0
         * only). The other 7 patterns (header_menu_button, header_dropdown_hover,
         * table_action_button, form_input_field, drawer_visible, tab_switch,
         * select_dropdown, modal_trigger) are removed — those controls are located
         * by page_template.py.tpl / shared_ui_helpers.py.tpl via semantic_locator
         * fields (label, menu_path, container_anchor, target.type). DNA is reserved
         * for dynamic-text controls that semantic_locator cannot find.
         *
         * Only 1 pattern remains: project_selector Step 0 (action text
         * "Select '<project_name>' in project navigator"). Mirrors case_importer.py
         * build_test_step_complete Step 0 injection. This is immune to step
         * reordering/insertion because it matches action text, not step_no.
         */

        // Pattern: project_selector Step 0 — "Select '<project_name>' in project navigator"
        // Mirrors case_importer.py build_test_step_complete Step 0 (single quotes).
        private static readonly Regex ProjectSelectorPattern = new Regex(
            @"^Select\s+['""]([^'""]+)['""]\s+in\s+project\s+navigator",
            RegexOptions.IgnoreCase | RegexOptions.Compiled);

        private static string ReinjectDnaFields(string standardizedBase64, string originalBase64)
        {
            if (string.IsNullOrEmpty(standardizedBase64))
                return standardizedBase64;

            try
            {
                // Decode standardized JSON (original is no longer needed for step_no matching,
                // but kept for signature compatibility and potential future use)
                string standardizedJson = SecurityHelper.IsBase64String(standardizedBase64)
                    ? SecurityHelper.Base64Decoded(standardizedBase64) : standardizedBase64;

                var stdObj = JObject.Parse(standardizedJson);
                var stdSteps = stdObj["steps"] as JArray;
                if (stdSteps == null)
                    return standardizedBase64;

    // Inject DNA fields by matching action text against DNA patterns
                int reinjected = 0;
                int skippedHasDna = 0;
                int skippedNoAction = 0;
                int noMatch = 0;
                foreach (var s in stdSteps)
                {
                    var stepNo = s["step_no"]?.Value<int>() ?? 0;
                    var hint = s["intent_hint"] as JObject;
                    if (hint == null)
                    {
                        hint = new JObject();
                        s["intent_hint"] = hint;
                    }

                    // Skip if dna_id already present (don't override)
                    if (hint["dna_id"] != null)
                    {
                        skippedHasDna++;
                        LogHelper.Debug(
                            $"[DnaReinject] Step {stepNo}: SKIP (dna_id already present: " +
                            $"'{hint["dna_id"]}')");
                        continue;
                    }

                    var action = s["action"]?.Value<string>() ?? "";
                    if (string.IsNullOrEmpty(action))
                    {
                        skippedNoAction++;
                        LogHelper.Debug(
                            $"[DnaReinject] Step {stepNo}: SKIP (empty action text)");
                        continue;
                    }

                    var dnaFields = MatchDnaPattern(action);
                    if (dnaFields == null)
                    {
                        noMatch++;
                        LogHelper.Debug(
                            $"[DnaReinject] Step {stepNo}: NO MATCH (action='{action}')");
                        continue;
                    }

                    hint["dna_id"] = dnaFields["dna_id"];
                    if (dnaFields["dna_params"] != null)
                        hint["dna_params"] = dnaFields["dna_params"];
                    if (dnaFields["fallback_ead_alias"] != null)
                        hint["fallback_ead_alias"] = dnaFields["fallback_ead_alias"];
                    reinjected++;
                    LogHelper.Info(
                        $"[DnaReinject] Step {stepNo}: MATCHED (action='{action}', " +
                        $"dna_id='{dnaFields["dna_id"]}', " +
                        $"fallback_ead_alias='{dnaFields["fallback_ead_alias"]}')");
                }

                LogHelper.Info(
                    $"[DnaReinject] Summary: total_steps={stdSteps.Count}, " +
                    $"reinjected={reinjected}, skipped_has_dna={skippedHasDna}, " +
                    $"skipped_no_action={skippedNoAction}, no_match={noMatch}");

                if (reinjected > 0)
                {
                    return SecurityHelper.Base64Encoded(stdObj.ToString(Newtonsoft.Json.Formatting.None));
                }

                return standardizedBase64;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[DnaReinject] Failed (non-fatal): {ex.Message}");
                return standardizedBase64;
            }
        }

        /// <summary>
        /// Match action text against DNA patterns (mirrors case_importer.py
        /// build_test_step_complete Step 0 injection).
        ///
        /// Only 1 pattern (project_selector Step 0). Other 7 patterns removed per
        /// dna-handshake-rescope-and-cascade-discovery spec — those controls are
        /// located by template via semantic_locator fields (label, menu_path,
        /// container_anchor, target.type).
        ///
        /// Returns JObject with dna_id/dna_params/fallback_ead_alias, or null if
        /// no match.
        /// </summary>
        private static JObject MatchDnaPattern(string action)
        {
            if (string.IsNullOrEmpty(action))
                return null;

            // Pattern: project_selector Step 0 — "Select '<project_name>' in project navigator"
            var m = ProjectSelectorPattern.Match(action);
            if (m.Success)
            {
                return new JObject
                {
                    ["dna_id"] = "project_selector",
                    ["dna_params"] = new JObject { ["project_name"] = m.Groups[1].Value },
                    ["fallback_ead_alias"] = "project_navigator"
                };
            }

            return null;
        }

        /// <summary>
        /// P-Fix-DnaPreservePostHarness (Task 14.6, 2026-08-20):
        /// Restore dna_id in IntentHints after harness standardize overwrites it.
        ///
        /// Harness standardize regenerates ALL IntentHint entries with Source=
        /// "harness_standardize", dropping dna_id from Step 1 (project navigator).
        /// This method finds Step 1 in old IntentHints that had dna_id=project_selector
        /// (Source="harness_dna") and restores dna_id/dna_params/fallback_ead_alias
        /// into the new IntentHints Step 1 Target.
        ///
        /// Returns restored JSON string, or null if no restoration was needed.
        /// </summary>
        private static string RestoreDnaIdInIntentHints(
            string newIntentHints, string oldIntentHints, long testCaseId)
        {
            try
            {
                if (string.IsNullOrEmpty(newIntentHints) || string.IsNullOrEmpty(oldIntentHints))
                    return null;

                var newArr = JArray.Parse(newIntentHints);
                var oldArr = JArray.Parse(oldIntentHints);

                // Find Step 1 with dna_id in old IntentHints (Source="harness_dna")
                // P-Fix-DnaRestorePollutionGuard: the FIRST dna-carrying entry may itself
                // be polluted. After an earlier mis-restore, Step2 (e.g. "click 'Capability
                // Insights'") carried dna_id=project_selector while standardize stripped
                // Step1's dna — the polluted Step2 then became the only "old DNA source",
                // its label self-matched the new Step2, and the mis-restore perpetuated
                // forever (batch 2026-08-30 17:19: 5 cases, Step2 click never navigated
                // to /capability-insights, Step3 fill died FORM_NOT_OPEN).
                // Gate: a dna entry is only a valid SOURCE when it itself looks like a
                // navigator step — label matches 'project navigator' pattern, or label
                // equals its own dna_params.project_name, or the step Action is 'select'.
                JObject oldDnaEntry = null;
                foreach (var oe in oldArr)
                {
                    var oldTarget = oe["Target"] as JObject;
                    if (oldTarget == null) continue;
                    var oldDnaId = oldTarget["dna_id"]?.Value<string>();
                    if (string.IsNullOrEmpty(oldDnaId))
                        continue;

                    var oeLabel = oldTarget["label"]?.Value<string>() ?? "";
                    var oeAction = oe["Action"]?.Value<string>()
                        ?? oldTarget["action"]?.Value<string>() ?? "";
                    var oeProjectName = oldTarget["dna_params"]?["project_name"]?.Value<string>() ?? "";

                    bool looksLikeNavigator =
                        Regex.IsMatch(oeLabel, @"project\s*navigator", RegexOptions.IgnoreCase)
                        || (!string.IsNullOrEmpty(oeProjectName)
                            && string.Equals(oeLabel, oeProjectName, StringComparison.OrdinalIgnoreCase))
                        || string.Equals(oeAction, "select", StringComparison.OrdinalIgnoreCase);

                    if (!looksLikeNavigator)
                    {
                        LogHelper.Info(
                            $"[DnaRestore] Case {testCaseId}: old dna entry (label='{oeLabel}', action='{oeAction}', " +
                            $"dna_id='{oldDnaId}') does not look like a navigator step — rejected as DNA source (pollution guard)");
                        continue;
                    }

                    oldDnaEntry = oldTarget;
                    break;
                }

                if (oldDnaEntry == null)
                {
                    LogHelper.Debug(
                        $"[DnaRestore] Case {testCaseId}: no dna_id found in old IntentHints — skip");
                    return null;
                }

                // Find the project-navigator step in new IntentHints that is MISSING dna_id.
                // P-Fix-DnaRestoreMisTarget (spec: harness-execution-contract-audit-and-p4-failures):
                // The old logic restored into the FIRST entry missing dna_id. When harness
                // standardize already regenerated Step1's dna (via ReinjectDnaFields), that
                // first gap was Step2 ("navigate 'header menu'") — the project_selector DNA
                // got injected into an unrelated menu-navigation step. Execution then ran
                // the project selector again (ProjectSelector → /home?refresh=<ts>), the L1
                // URL-changed check was fooled by the query-string timestamp, and Step3's
                // fill died with "Input not found" on the wrong page (batch 2026-08-30:
                // cases 8192/4480/3680 + Mode A 2288/1712).
                // Fix: restore ONLY into a semantically aligned entry — Target.label matching
                // the old DNA entry's label / project-navigator pattern. Mirrors
                // ReinjectDnaFields which matches action text (immune to step reordering).
                bool restored = false;
                var oldDnaLabel = oldDnaEntry["label"]?.Value<string>() ?? "";
                foreach (var ne in newArr)
                {
                    var newTarget = ne["Target"] as JObject;
                    if (newTarget == null) continue;

                    // Skip if already has dna_id
                    if (newTarget["dna_id"] != null)
                        continue;

                    // Semantic alignment gate: the entry's label must look like the
                    // project navigator step (e.g., "project navigator"), matching the
                    // old DNA entry's label. Unknown labels are never injected.
                    var newLabel = newTarget["label"]?.Value<string>() ?? "";
                    bool labelAligned =
                        (!string.IsNullOrEmpty(oldDnaLabel) && string.Equals(newLabel, oldDnaLabel, StringComparison.OrdinalIgnoreCase))
                        || (!string.IsNullOrEmpty(newLabel) && Regex.IsMatch(newLabel, @"project\s*navigator", RegexOptions.IgnoreCase));

                    // P-Fix-DnaRestorePollutionGuard (layer 2): the target step's Action
                    // must equal the DNA source step's Action — a select-typed navigator
                    // DNA must never be injected into a click-typed header-menu step,
                    // even when labels coincidentally match.
                    var newAction = ne["Action"]?.Value<string>()
                        ?? newTarget["action"]?.Value<string>() ?? "";
                    var oldDnaAction = oldDnaEntry["action"]?.Value<string>() ?? "";
                    bool actionAligned = string.IsNullOrEmpty(oldDnaAction)
                        || string.Equals(newAction, oldDnaAction, StringComparison.OrdinalIgnoreCase);
                    if (!labelAligned || !actionAligned)
                    {
                        LogHelper.Info(
                            $"[DnaRestore] Case {testCaseId}: StepNo={ne["StepNo"]} label='{newLabel}' action='{newAction}' " +
                            $"not aligned with dna entry (label='{oldDnaLabel}', action='{oldDnaAction}') — skip (mis-target guard)");
                        continue;
                    }

                    // Restore dna_id/dna_params/fallback_ead_alias from old entry
                    newTarget["dna_id"] = oldDnaEntry["dna_id"];
                    if (oldDnaEntry["dna_params"] != null)
                        newTarget["dna_params"] = oldDnaEntry["dna_params"];
                    if (oldDnaEntry["fallback_ead_alias"] != null)
                        newTarget["fallback_ead_alias"] = oldDnaEntry["fallback_ead_alias"];

                    // Update Source to indicate DNA was restored
                    ne["Source"] = "harness_dna_restored";

                    restored = true;
                    LogHelper.Info(
                        $"[DnaRestore] Case {testCaseId}: restored dna_id='{oldDnaEntry["dna_id"]}' " +
                        $"into StepNo={ne["StepNo"]} (label='{newLabel}')");
                    break;
                }

                if (!restored)
                {
                    LogHelper.Debug(
                        $"[DnaRestore] Case {testCaseId}: no step missing dna_id — skip");
                    return null;
                }

                return newArr.ToString(Formatting.None);
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[DnaRestore] Case {testCaseId}: restore failed — {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// P-Fix-ResolvedUrlPreservePostHarness (2026-09-02): restore
        /// resolved_url / resolved_menu_path in new IntentHints after harness
        /// re-standardize dropped them.
        ///
        /// Bug: harness standardize (Python) regenerates IntentHints entries
        /// from step text only — resolver-injected fields (resolved_url,
        /// resolved_menu_path) are NOT part of the step text, so they are
        /// silently dropped. The next run of the same case then fails at the
        /// menu-navigation step with "Navigation target 'X' not found" because
        /// the MCP template falls back to label-driven _navigate_menu.
        /// Evidence: 2026-09-02 DealForce batch — 21:00-22:06 zero nav
        /// failures (import-time resolved_url active), then runtime
        /// re-standardize overwrote IntentHints and 152/154 finished cases
        /// failed with Navigation target not found.
        ///
        /// Fix (mirrors P-Fix-DnaPreservePostHarness): the caller saved the
        /// OLD IntentHints before the harness ran; this method copies
        /// resolved_url / resolved_menu_path from semantically matching old
        /// entries into new entries that are MISSING them. Entries that
        /// already carry a resolved value are never overwritten (the current
        /// resolver output is authoritative — same policy as
        /// P-Fix-FastPathResolvedUrl).
        ///
        /// Semantic alignment gate: old/new entries match when action and
        /// value (or label) are equal — immune to step renumbering from the
        /// project-switch prepend (same idea as the DnaRestore mis-target
        /// guard; unknown targets are never injected).
        /// </summary>
        private static string RestoreResolvedFieldsInIntentHints(
            string newIntentHints, string oldIntentHints, long testCaseId)
        {
            try
            {
                if (string.IsNullOrEmpty(newIntentHints) || string.IsNullOrEmpty(oldIntentHints))
                    return null;

                var newArr = JArray.Parse(newIntentHints);
                var oldArr = JArray.Parse(oldIntentHints);

                bool restored = false;
                foreach (var ne in newArr)
                {
                    var newTarget = ne["Target"] as JObject;
                    if (newTarget == null) continue;

                    bool missingUrl = string.IsNullOrEmpty(newTarget["resolved_url"]?.Value<string>());
                    bool missingPath = string.IsNullOrEmpty(newTarget["resolved_menu_path"]?.Value<string>());
                    if (!missingUrl && !missingPath) continue;

                    foreach (var oe in oldArr)
                    {
                        var oldTarget = oe["Target"] as JObject;
                        if (oldTarget == null) continue;

                        var oldUrl = oldTarget["resolved_url"]?.Value<string>();
                        var oldPath = oldTarget["resolved_menu_path"]?.Value<string>();
                        if (string.IsNullOrEmpty(oldUrl) && string.IsNullOrEmpty(oldPath)) continue;

                        // Semantic alignment: action + value/label (e.g.
                        // navigate + "Quote Analyzer"). StepNo alone is not
                        // trusted (project-switch prepend renumbers steps).
                        var newAction = ne["Action"]?.Value<string>()
                            ?? newTarget["action"]?.Value<string>() ?? "";
                        var oldAction = oe["Action"]?.Value<string>()
                            ?? oldTarget["action"]?.Value<string>() ?? "";
                        var newValue = newTarget["value"]?.Value<string>()
                            ?? newTarget["label"]?.Value<string>() ?? "";
                        var oldValue = oldTarget["value"]?.Value<string>()
                            ?? oldTarget["label"]?.Value<string>() ?? "";

                        bool aligned =
                            string.Equals(newAction, oldAction, StringComparison.OrdinalIgnoreCase)
                            && !string.IsNullOrEmpty(newValue)
                            && string.Equals(newValue, oldValue, StringComparison.OrdinalIgnoreCase);
                        if (!aligned) continue;

                        if (missingUrl && !string.IsNullOrEmpty(oldUrl))
                        {
                            newTarget["resolved_url"] = oldUrl;
                            restored = true;
                        }
                        if (missingPath && !string.IsNullOrEmpty(oldPath))
                        {
                            newTarget["resolved_menu_path"] = oldPath;
                            restored = true;
                        }
                        LogHelper.Info(
                            $"[ResolvedRestore] Case {testCaseId}: restored resolved_url='{oldUrl}' / " +
                            $"resolved_menu_path='{oldPath}' into StepNo={ne["StepNo"]} (action='{newAction}', value='{newValue}')");
                        break;
                    }
                }

                if (!restored)
                {
                    LogHelper.Debug(
                        $"[ResolvedRestore] Case {testCaseId}: no step missing resolved fields — skip");
                    return null;
                }

                return newArr.ToString(Formatting.None);
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[ResolvedRestore] Case {testCaseId}: restore failed — {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// Task 15.2: Delegate standardization to the harness pipeline.
        /// Called when a case is STALE (modified after last IntentHint standardize).
        ///
        /// This replaces the runtime StandardizeViaOpenAiAsync LLM call with a
        /// harness delegation that uses the same 01-StandardizeTestSteps-System.txt
        /// prompt + project knowledge injection.
        ///
        /// The method:
        /// 1. Calls HarnessBLL.StartCasePipeline to start harness in background
        /// 2. Polls GetStatus(jobId) until the harness job completes
        /// 3. Returns success/failure
        ///
        /// Graceful degradation:
        /// - If harness fails AND case has old IntentHints → use old data (warning)
        /// - If harness fails AND no IntentHints → return false (caller fails fast)
        /// </summary>
        private async Task<bool> TriggerHarnessStandardizeAsync(
            TestCaseRunHistoryEntity runHistory,
            long testCaseId,
            string runGuid)
        {
            try
            {
                LogHelper.Info(
                    $"[Engine] Task 15.2: Triggering harness standardize for case {testCaseId} " +
                    $"(runGuid={runGuid}) — case was modified after last standardize");

                // P-Fix-DnaPreservePostHarness (Task 14.6, 2026-08-20):
                // Harness standardize (Python) overwrites IntentHints via API, dropping
                // dna_id from Step 1 (project navigator). case_importer.py originally
                // emits Step 1 with dna_id=project_selector, Source="harness_dna". But
                // harness standardize regenerates ALL entries with Source="harness_standardize"
                // and empty fields → Step 1 loses dna_id → execution falls to LLM fallback
                // → AMBIG-1 ambiguity → "Menu item 'Testing Coworker' not found in path
                // 'project navigator->Testing Coworker'".
                // Fix: save old IntentHints BEFORE harness runs, restore dna_id AFTER.
                var oldTcEntity = await _testCaseBll.GetEntity(testCaseId);
                var oldIntentHints = oldTcEntity?.Data?.IntentHints;

                // Step 1: Start harness pipeline for this case (standardize + resolver only)
                var harnessBll = new HarnessBLL();
                var caseParams = new CaseHarnessParams
                {
                    CaseId = testCaseId,
                    Stages = "standardize,resolver",  // Task 15.5: standardize_resolver_only strategy
                };
                var jobId = await harnessBll.StartCasePipeline(caseParams);

                LogHelper.Info(
                    $"[Engine] Task 15.2: Harness job started — caseId={testCaseId}, jobId={jobId}");

                // Step 2: Poll for completion (max 5 minutes, poll every 3 seconds)
                var maxWait = TimeSpan.FromMinutes(5);
                var pollInterval = TimeSpan.FromSeconds(3);
                var startTime = DateTime.UtcNow;
                var deadline = startTime + maxWait;

                while (DateTime.UtcNow < deadline)
                {
                    await Task.Delay(pollInterval);

                    // NOTE: HarnessBLL.GetStatus is synchronous (returns HarnessStatusResult,
                    // not Task<HarnessStatusResult>) — do not await it.
                    var status = harnessBll.GetStatus(jobId);
                    if (status == null) continue;

                    var statusStr = status.Status ?? "";
                    if (statusStr.Equals("completed", StringComparison.OrdinalIgnoreCase) ||
                        statusStr.Equals("success", StringComparison.OrdinalIgnoreCase))
                    {
                        LogHelper.Info(
                            $"[Engine] Task 15.2: Harness standardize COMPLETED — caseId={testCaseId}, " +
                            $"jobId={jobId}, duration={(DateTime.UtcNow - startTime).TotalSeconds:F1}s");

                        // Reload the case entity to get fresh IntentHints + TestStepComplete
                        var refreshedTcEntity = await _testCaseBll.GetEntity(testCaseId);
                        var refreshedTc = refreshedTcEntity?.Data;
                        if (refreshedTc != null)
                        {
                            // P-Fix-HarnessTscGuard (Task 14.4, 2026-08-20):
                            // Harness standardize stage must produce BOTH TestStepComplete
                            // (structured JSON) AND IntentHints. Previously, if IntentHints
                            // were already populated (from a prior harness run) but
                            // TestStepComplete was NULL (cleared by stale-value cleanup),
                            // this method returned true without updating TestStepComplete.
                            // That caused needsStandardization=false → skipped LLM fallback
                            // → CaseExecutionOrchestrator failed with "not standardized JSON".
                            // Fix: require BOTH fields to be populated before returning true.
                            bool hasTsc = !string.IsNullOrEmpty(refreshedTc.TestStepComplete);
                            bool hasHints = !string.IsNullOrEmpty(refreshedTc.IntentHints);

                            // P-Fix-DnaPreservePostHarness (Task 14.6, 2026-08-20):
                            // Restore dna_id in IntentHints Step 1 if harness standardize
                            // dropped it. Harness regenerates ALL entries with Source=
                            // "harness_standardize", overwriting the original "harness_dna"
                            // entry that carried dna_id=project_selector. Without dna_id,
                            // execution falls to LLM fallback → AMBIG-1 → menu_path fail.
                            //
                            // P-Fix-OppLockFreeDnaRestore (2026-08-21): Replace SaveForm
                            // with IntentHintBLL.UpdateIntentHintsAsync (direct SQL) to
                            // avoid optimistic-lock ("Concurrent modification detected")
                            // exceptions during batch execution. When multiple cases run
                            // concurrently, another case's consolidate step can modify
                            // the TestCaseEntity between GetEntity and SaveForm, causing
                            // BaseVersion mismatch. UpdateIntentHintsAsync uses a direct
                            // SQL UPDATE on the IntentHints column only, bypassing the
                            // optimistic-lock check entirely.
                            if (hasHints && !string.IsNullOrEmpty(oldIntentHints))
                            {
                                /* P-Fix-ResolvedUrlPreservePostHarness (2026-09-02):
                                 * chain the dna_id restore and the resolved_url /
                                 * resolved_menu_path restore over the SAME array and
                                 * persist the merged result once. Previously only
                                 * dna_id was protected — harness re-standardize also
                                 * drops resolver-injected fields, and the next run
                                 * failed with "Navigation target 'X' not found"
                                 * (Evidence: 2026-09-02 DealForce batch, 152/154
                                 * finished cases failed after IntentHints rewrite). */
                                var mergedHints = refreshedTc.IntentHints;
                                var dnaRestored = RestoreDnaIdInIntentHints(
                                    mergedHints, oldIntentHints, testCaseId);
                                if (dnaRestored != null) mergedHints = dnaRestored;
                                var resolvedRestored = RestoreResolvedFieldsInIntentHints(
                                    mergedHints, oldIntentHints, testCaseId);
                                if (resolvedRestored != null) mergedHints = resolvedRestored;

                                if (!ReferenceEquals(mergedHints, refreshedTc.IntentHints))
                                {
                                    var restoreBll = new IntentHintBLL();
                                    var restoreResult = await restoreBll.UpdateIntentHintsAsync(
                                        testCaseId, mergedHints, DateTime.UtcNow,
                                        "harness_standardize");
                                    if (restoreResult.Tag == 1)
                                    {
                                        LogHelper.Info(
                                            $"[Engine] Task 14.6: Restored dna_id/resolved fields in IntentHints " +
                                            $"for case {testCaseId} (direct SQL — no optimistic lock)");
                                    }
                                    else
                                    {
                                        LogHelper.Warn(
                                            $"[Engine] Task 14.6: dna_id/resolved restore returned Tag=0 " +
                                            $"for case {testCaseId}: {restoreResult.Message}");
                                    }
                                }
                            }

                            if (hasTsc)
                            {
                                // Write to TestCase.TSC (Phase A migration) — not RunHistory
                                await _testCaseBll.UpdateTestStepCompleteFieldAsync(
                                    testCaseId, refreshedTc.TestStepComplete);

                                /* P-Fix-StandardizerVersionGateBatch (2026-09-11): sync the
                                 * refreshed TSC into runHistory BEFORE the caller's
                                 * DNA-reinject block runs. That block re-persists
                                 * runHistory.TestStepComplete back to TestCase — with the
                                 * OLD reused-RunHistory TSC it would silently CLOBBER the
                                 * harness-fresh TSC written above. In-memory only: the
                                 * caller's reinject keeps operating on what this run
                                 * actually executes (same pattern as the FRESH branch). */
                                runHistory.TestStepComplete = refreshedTc.TestStepComplete;
                            }

                            if (hasTsc && hasHints)
                            {
                                LogHelper.Info(
                                    $"[Engine] Task 15.2: Harness standardize COMPLETED with both TSC+IntentHints " +
                                    $"for case {testCaseId} — obtainedAt={refreshedTc.IntentHintObtainedAt:O}");
                                return true;
                            }
                            else
                            {
                                LogHelper.Warn(
                                    $"[Engine] Task 15.2: Harness completed but incomplete for case {testCaseId} — " +
                                    $"TestStepComplete={(hasTsc ? "OK" : "NULL")}, IntentHints={(hasHints ? "OK" : "NULL")}. " +
                                    $"Returning false to trigger LLM standardization fallback.");
                                return false;
                            }
                        }
                        return false;
                    }

                    if (statusStr.Equals("failed", StringComparison.OrdinalIgnoreCase) ||
                        statusStr.Equals("error", StringComparison.OrdinalIgnoreCase))
                    {
                        LogHelper.Error(
                            $"[Engine] Task 15.2: Harness standardize FAILED — caseId={testCaseId}, " +
                            $"jobId={jobId}, error={status.Error ?? "(unknown)"}");
                        return false;
                    }
                }

                // Timeout
                LogHelper.Warn(
                    $"[Engine] Task 15.2: Harness standardize TIMEOUT (5 min) — caseId={testCaseId}, " +
                    $"jobId={jobId}. Falling back to old IntentHints if available.");
                return false;
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[Engine] Task 15.2: TriggerHarnessStandardizeAsync exception — caseId={testCaseId}: {ex.Message}");
                return false;
            }
        }

        /* Spec Task 7.2: StandardizeViaOpenAiAsync method removed — the runtime
         * LLM standardize fallback path has been removed from Run From Start.
         * When needsStandardization is true after harness delegation, the runtime
         * returns harness_not_run error directly (see line ~579).
         * DNA reinjection from TSC (SubTask 7.3) was part of this path and is
         * also removed. */

        /// <summary>
        /// Run Standard 重新标准化 (v6.0 P1: Mode 2 — 只重新生成 intent_hint)
        ///
        /// 架构决策 (2026-07-06): Run Standard 也触发 LLM 标准化，跟 Run From Start 行为一致。
        /// 区别: Run From Start 用 TestCaseDetail 作 input (Mode 1: 拆分+规范化+生成intent_hint);
        ///       Run Standard 用当前 TestStepComplete 作 input (Mode 2: 只重新生成 intent_hint，保留用户编辑)。
        ///
        /// 流程:
        ///   1. 解码 Base64 (TestStepComplete 通常是 Base64 编码)
        ///   2. 调 OrchestratorOpenAiService.StandardizeTestSteps (复用 01-StandardizeTestSteps-System.txt prompt)
        ///   3. Base64 编码 → 返回 StandardizeResult
        ///
        /// 失败时返回 Success=false，Controller 走 graceful degradation (用原 TestStepComplete)。
        /// </summary>
        /// <param name="testStepCompleteEncoded">当前 TestStepComplete (可能 Base64 编码，可能含 intent_hint)</param>
        /// <param name="projectId">项目ID，用于知识库路由</param>
        /// <param name="testCaseId">Task 15.4: TestCase ID for dirty-flag check.
        ///   When > 0 AND IntentHintSource=db, checks BaseModifyTime vs
        ///   IntentHintObtainedAt. FRESH cases skip LLM (use DB IntentHints);
        ///   STALE cases fall through to LLM standardize. When 0 (default),
        ///   keeps existing behavior (always skip LLM in db mode).</param>
        /// <param name="cancellationToken">取消令牌</param>
        public async Task<StandardizeResult> StandardizeTestStepsForRunStandardAsync(
            string testStepCompleteEncoded, long projectId,
            long testCaseId = 0,
            CancellationToken cancellationToken = default)
        {
            var start = DateTime.Now;

            try
            {
                if (string.IsNullOrEmpty(testStepCompleteEncoded))
                {
                    return new StandardizeResult
                    {
                        Success = false,
                        ErrorMessage = "TestStepComplete is empty"
                    };
                }

                /* Task 8 SubTask 8.2 (A2): When IntentHintSource=db, skip the LLM
                 * standardize call. IntentHint is read from DB IntentHints column
                 * and applied to steps in Phase1_ParseStandardizedStepsAsync via
                 * IntentHintLoader. We return the original testStepCompleteEncoded
                 * unchanged so the Controller's downstream merge logic (variable
                 * contracts) still works.
                 *
                 * Spec: "Run Standard 不再'重新标准化'" — DB IntentHints is the
                 * single source of truth; runtime LLM standardize is redundant.
                 *
                 * Why return Success=true with original input: the Controller
                 * treats Success=true as "use this standardized output". Returning
                 * the original input preserves user-edited steps (parameter,
                 * contractType) that the LLM would have stripped. IntentHint
                 * override happens later in Phase1. */
                if (IsIntentHintDbSource)
                {
                    /* Task 15.3 + 15.4: Dirty-flag check for Run From Standard.
                     *
                     * When testCaseId is provided (> 0), check whether the case
                     * was edited after the last harness standardize:
                     *   - FRESH (BaseModifyTime <= IntentHintObtainedAt): skip
                     *     LLM, return original input. IntentHint is applied from
                     *     DB in Phase1 via IntentHintLoader. (Same as existing
                     *     Task 8 behavior.)
                     *   - STALE (BaseModifyTime > IntentHintObtainedAt): the case
                     *     was edited after last standardize. In batch mode,
                     *     per-case harness delegation is too slow (5 min/case ×
                     *     N cases), so we fall through to the runtime LLM
                     *     standardize (existing path). Users can run the
                     *     harness_suite button for bulk re-standardization.
                     *
                     * When testCaseId is 0 (not provided / backward compat),
                     * keep existing behavior: always skip LLM and return
                     * original input. */
                    bool skipLlm = true;

                    if (testCaseId > 0)
                    {
                        try
                        {
                            var tcEntity = await _testCaseBll.GetEntity(testCaseId);
                            var tc = tcEntity?.Data;
                            if (tc != null)
                            {
                                var modifyTime = tc.BaseModifyTime ?? DateTime.MinValue;
                                var obtainedAt = tc.IntentHintObtainedAt ?? DateTime.MinValue;
                                bool isStale = modifyTime > obtainedAt;

                                if (isStale)
                                {
                                    LogHelper.Warn(
                                        $"[RunStandardStandardize] Task 15.4: Case {testCaseId} is STALE " +
                                        $"(modified {modifyTime:O} > obtained {obtainedAt:O}) — falling through " +
                                        $"to LLM standardize. Recommend running harness_suite for bulk re-standardization.");
                                    skipLlm = false;
                                }
                                else
                                {
                                    LogHelper.Info(
                                        $"[RunStandardStandardize] Task 15.4: Case {testCaseId} is FRESH " +
                                        $"(modified {modifyTime:O} <= obtained {obtainedAt:O}) — using DB " +
                                        $"IntentHints, skipping LLM standardize.");
                                }
                            }
                            else
                            {
                                LogHelper.Warn(
                                    $"[RunStandardStandardize] Task 15.4: TestCaseId={testCaseId} not found " +
                                    $"in DB — cannot check dirty flag, using default skip-LLM behavior.");
                            }
                        }
                        catch (Exception dirtyEx)
                        {
                            LogHelper.Warn(
                                $"[RunStandardStandardize] Task 15.4: Dirty-flag check failed for " +
                                $"TestCaseId={testCaseId}: {dirtyEx.Message} — using default skip-LLM behavior.");
                        }
                    }

                    if (skipLlm)
                    {
                        LogHelper.Info(
                            $"[RunStandardStandardize] Task 8: IntentHintSource=db, skipping LLM " +
                            $"standardize for ProjectId={projectId}. Returning original TestStepComplete " +
                            $"(IntentHint will be applied from DB in Phase1).");

                        await _executionTraceBll.WriteTraceAsync(
                            runGuid: null, suiteId: 0, testCaseId: testCaseId,
                            "RunStandardStandardize", "SkipLlm",
                            startTime: start, endTime: DateTime.Now,
                            outputSnapshot: JsonConvert.SerializeObject(new
                            {
                                intentHintSource = "db",
                                testCaseId,
                                inputLength = testStepCompleteEncoded.Length,
                                reason = "Task 8: DB IntentHints available, skipping runtime LLM standardize"
                            }));

                        return new StandardizeResult
                        {
                            Success = true,
                            StandardizedSteps = testStepCompleteEncoded
                        };
                    }
                    /* Spec Task 7.1: STALE case — runtime LLM standardize removed.
                     * Return harness_not_run error so the caller knows the case needs
                     * re-standardization via the harness pipeline. The runtime no
                     * longer falls back to LLM standardize (TSC decode + LLM call
                     * path removed). */
                    LogHelper.Warn(
                        $"[RunStandardStandardize] harness_not_run: Case {testCaseId} is STALE " +
                        $"(edited after last harness standardize). Run harness standardize to refresh " +
                        $"IntentHints. Runtime LLM standardize has been removed (Spec Task 7.1).");

                    await _executionTraceBll.WriteTraceAsync(
                        runGuid: null, suiteId: 0, testCaseId: testCaseId,
                        "RunStandardStandardize", "Failed",
                        startTime: start, endTime: DateTime.Now,
                        errorMessage: "harness_not_run: Case is STALE, runtime LLM standardize removed (Spec Task 7.1)");

                    return new StandardizeResult
                    {
                        Success = false,
                        ErrorMessage = "harness_not_run: TestStepComplete is STALE. Run harness standardize first. (Runtime LLM standardize removed per Spec Task 7.1)"
                    };
                }

                /* Spec Task 7.1: Legacy non-db path removed. IsIntentHintDbSource is
                 * always true (Task 6), so this path is unreachable. Kept for compile
                 * safety — the runtime no longer decodes TSC or calls LLM here. */
                return new StandardizeResult
                {
                    Success = false,
                    ErrorMessage = "harness_not_run: Legacy non-db IntentHint path is no longer supported. Run harness standardize first."
                };
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[RunStandardStandardize] ProjectId={projectId}, exception: {ex.Message}");
                return new StandardizeResult
                {
                    Success = false,
                    ErrorMessage = ex.Message
                };
            }
        }

        /// <summary>
        /// Spec Task 7.1: CallStandardizeLlmAsync method removed — the runtime LLM
        /// standardize call path has been removed from StandardizeTestStepsForRunStandardAsync.
        /// STALE cases now return harness_not_run error instead of calling LLM.
        /// Kept as a marker comment for traceability.
        ///
        /// P3-RecordedLocator: Re-inject recorder-captured fields that the LLM may have
        /// stripped during re-standardization (Mode 2).
        ///
        /// The standardize prompt (01-StandardizeTestSteps-System.txt) defines a fixed
        /// intent_hint schema that does NOT include `recorded_locator` or `container_anchor`.
        /// When the LLM re-generates intent_hint in Mode 2, it may silently drop these
        /// recorder-captured fields, breaking the recorded-locator first-priority location
        /// strategy in execution templates.
        ///
        /// This method matches steps by step_no between input and output JSON, and copies
        /// `recorded_locator` and `container_anchor` from input to output when they are
        /// present in input but absent in output. Both top-level intent_hint fields and
        /// nested target.semantic_locator fields are handled.
        ///
        /// Spec: recorder-selector-first-location/spec.md "Recorded Locator in IntentHint"
        ///   — "recorded_locator survives through StandardizeTestStepsForRunStandardAsync"
        /// </summary>
        /// <param name="inputJson">Decoded input TestStepComplete JSON (before LLM)</param>
        /// <param name="outputJson">LLM output JSON (after standardization)</param>
        /// <returns>Output JSON with recorder fields preserved; returns outputJson unchanged on any parse error</returns>
        public static string PreserveRecorderFieldsThroughStandardization(string inputJson, string outputJson)
        {
            return PreserveRecorderFieldsThroughStandardization(inputJson, outputJson, null);
        }

        /// <summary>
        /// Overload with fallbackJson: when inputJson's record_intenthint is empty/stripped
        /// (e.g., after a previous LLM pass), restore from TestCaseEntity.TestStepComplete
        /// which is the immutable authoritative source of recorder-captured data.
        /// Plan-A: breaks the "backup death loop" where backup = last run's standardized
        /// output (already stripped of record_intenthint).
        /// </summary>
        /// <param name="inputJson">Decoded input TestStepComplete JSON (before LLM, may be stripped)</param>
        /// <param name="outputJson">LLM output JSON (after standardization)</param>
        /// <param name="fallbackJson">Decoded TestCaseEntity.TestStepComplete (original saved version, never LLM-polluted). null to skip.</param>
        public static string PreserveRecorderFieldsThroughStandardization(string inputJson, string outputJson, string fallbackJson)
        {
            if (string.IsNullOrEmpty(inputJson) || string.IsNullOrEmpty(outputJson))
                return outputJson;

            try
            {
                /* Parse input — extract per-step recorder fields keyed by step_no.
                 * Accept both {"steps":[...]} object format and [...] array format. */
                var inputSteps = ExtractStepsArray(inputJson);
                if (inputSteps == null || inputSteps.Count == 0)
                    return outputJson;

                /* Plan-A: parse fallback (TestCaseEntity.TestStepComplete) for record_intenthint
                 * recovery. When input's record_intenthint is empty (stripped by previous LLM pass),
                 * we fall back to the original saved version. */
                var fallbackFieldsByStepNo = new Dictionary<int, JToken>();
                if (!string.IsNullOrEmpty(fallbackJson))
                {
                    var fallbackSteps = ExtractStepsArray(fallbackJson);
                    if (fallbackSteps != null)
                    {
                        foreach (var fbStep in fallbackSteps)
                        {
                            var fbStepNo = fbStep?["step_no"]?.Value<int>() ?? 0;
                            if (fbStepNo == 0) continue;
                            var fbToken = fbStep?["record_intenthint"];
                            /* Only non-empty string tokens are useful as fallback */
                            if (fbToken != null && fbToken.Type == JTokenType.String)
                            {
                                var fbStr = fbToken.Value<string>();
                                if (!string.IsNullOrWhiteSpace(fbStr))
                                    fallbackFieldsByStepNo[fbStepNo] = fbToken;
                            }
                            else if (fbToken != null && fbToken.Type == JTokenType.Object)
                            {
                                fallbackFieldsByStepNo[fbStepNo] = fbToken;
                            }
                        }
                    }
                }

                var recorderFieldsByStepNo = new Dictionary<int, (JToken RecordedLocator, JToken ContainerAnchor, JToken RecordIntentHint, JToken Parameter, JToken ContractType)>();
                foreach (var step in inputSteps)
                {
                    var stepNo = step?["step_no"]?.Value<int>() ?? 0;
                    if (stepNo == 0) continue;
                    /* P-Fix-RecordIntentHint: recorder-captured fields live in the
                     * "record_intenthint" (snake_case) field produced by MCP nl_converter,
                     * NOT in the "intent_hint" (camelCase) field produced by the standardize
                     * pass. record_intenthint is IMMUTABLE — standardization must NOT
                     * overwrite it. When a user edits a step (action/parameter changed),
                     * TestStepSaveMergeHelper clears record_intenthint.
                     *
                     * Important: record_intenthint is stored as a JSON STRING (not a nested
                     * object), so we must parse it first. intent_hint is already a nested
                     * object. Prefer record_intenthint (has recorder data) over intent_hint
                     * (may have been re-parsed and lost recorder fields). */
                    var recordIntentHintToken = step?["record_intenthint"];
                    /* Plan-A: if input's record_intenthint is empty/stripped, use fallback
                     * (TestCaseEntity.TestStepComplete) to recover original recorder data. */
                    bool isInputTokenEmpty = recordIntentHintToken == null
                        || (recordIntentHintToken.Type == JTokenType.String
                            && string.IsNullOrWhiteSpace(recordIntentHintToken.Value<string>()));
                    if (isInputTokenEmpty && fallbackFieldsByStepNo.TryGetValue(stepNo, out var fbToken))
                    {
                        recordIntentHintToken = fbToken;
                    }
                    var hint = ParseHintToken(recordIntentHintToken) ?? step?["intent_hint"] as JObject;
                    if (hint == null) continue;

                    /* recorded_locator: check both top-level and nested semantic_locator paths */
                    var recordedLocator = hint["recorded_locator"]
                                          ?? hint["target"]?["semantic_locator"]?["recorded_locator"];
                    /* container_anchor: same dual-path extraction */
                    var containerAnchor = hint["container_anchor"]
                                          ?? hint["target"]?["semantic_locator"]?["container_anchor"];

                    /* CP5 fix: preserve harness-declared variable contract fields.
                     * The Standardize LLM prompt schema (01-StandardizeTestSteps-System.txt L98-121)
                     * only includes step_no/action/expectation/intent_hint — parameter and
                     * contractType are DROPPED during re-standardization. Without preservation,
                     * execution-side variable contract lookup (OrchestratorStepExecutor L6736-6755)
                     * finds nothing and skips GenPhase script replacement, falling back to
                     * text-based {timestamp}/{random} scanning (UnifiedExecutionVariableReplacer).
                     * Preserving these fields ensures the harness-declared Out variable names
                     * (e.g., parameter="AutoTest-{timestamp}", contractType=1) survive to execution. */
                    var parameterToken = step?["parameter"];
                    var contractTypeToken = step?["contractType"];

                    if (recordedLocator != null || containerAnchor != null || recordIntentHintToken != null
                        || parameterToken != null || contractTypeToken != null)
                    {
                        /* Plan-A: only store non-empty recordIntentHintToken to avoid
                         * overwriting output with empty strings. */
                        if (isInputTokenEmpty && recordIntentHintToken == null)
                        {
                            /* Both input and fallback are empty — store without RecordIntentHint */
                            recorderFieldsByStepNo[stepNo] = (recordedLocator, containerAnchor, null, parameterToken, contractTypeToken);
                        }
                        else
                        {
                            recorderFieldsByStepNo[stepNo] = (recordedLocator, containerAnchor, recordIntentHintToken, parameterToken, contractTypeToken);
                        }
                    }
                }

                if (recorderFieldsByStepNo.Count == 0)
                    return outputJson;

                /* Parse output — patch each step's intent_hint with missing recorder fields */
                var outputObj = JObject.Parse(outputJson);
                var outputSteps = outputObj["steps"] as JArray;
                if (outputSteps == null || outputSteps.Count == 0)
                    return outputJson;

                int patchedCount = 0;
                foreach (var step in outputSteps)
                {
                    var stepNo = step?["step_no"]?.Value<int>() ?? 0;
                    if (stepNo == 0) continue;
                    if (!recorderFieldsByStepNo.TryGetValue(stepNo, out var fields))
                        continue;

                    /* P-Fix-RecordIntentHint: preserve the immutable record_intenthint
                     * field in the output JSON. The LLM standardize pass does not know
                     * about this field and will drop it. We copy it verbatim from the
                     * input so it survives standardization and reaches RunHistory.
                     * This is the authoritative source of recorder-captured selector data. */
                    if (fields.RecordIntentHint != null && step["record_intenthint"] == null)
                    {
                        step["record_intenthint"] = fields.RecordIntentHint.DeepClone();
                        patchedCount++;
                    }

                    /* Ensure intent_hint exists (LLM should have added it; if not, skip) */
                    var hint = step["intent_hint"] as JObject;
                    if (hint == null) continue;

                    /* Inject recorded_locator if missing in output */
                    if (fields.RecordedLocator != null && hint["recorded_locator"] == null)
                    {
                        /* Check nested path too before injecting (avoid duplicate) */
                        var nestedRecorded = hint["target"]?["semantic_locator"]?["recorded_locator"];
                        if (nestedRecorded == null)
                        {
                            hint["recorded_locator"] = fields.RecordedLocator.DeepClone();
                            patchedCount++;
                        }
                    }

                    /* Inject container_anchor if missing in output (same pattern) */
                    if (fields.ContainerAnchor != null && hint["container_anchor"] == null)
                    {
                        var nestedAnchor = hint["target"]?["semantic_locator"]?["container_anchor"];
                        if (nestedAnchor == null)
                        {
                            hint["container_anchor"] = fields.ContainerAnchor.DeepClone();
                            patchedCount++;
                        }
                    }

                    /* CP5 fix: re-inject parameter/contractType that LLM dropped.
                     * These are top-level step fields (not inside intent_hint), so we
                     * patch them on the step object directly. Only inject if the output
                     * step is missing them (don't overwrite LLM-produced values). */
                    if (fields.Parameter != null && step["parameter"] == null)
                    {
                        step["parameter"] = fields.Parameter.DeepClone();
                        patchedCount++;
                    }
                    if (fields.ContractType != null && step["contractType"] == null)
                    {
                        step["contractType"] = fields.ContractType.DeepClone();
                        patchedCount++;
                    }
                }

                if (patchedCount > 0)
                {
                    LogHelper.Info(
                        $"[RunStandardStandardize] PreserveRecorderFields: re-injected " +
                        $"{patchedCount} recorder field(s) ({recorderFieldsByStepNo.Count} steps had recorder data) " +
                        $"that LLM dropped during re-standardization");
                    return outputObj.ToString(Formatting.None);
                }

                return outputJson;
            }
            catch (Exception ex)
            {
                /* Non-fatal: if preservation fails, return original output (LLM output is still valid) */
                LogHelper.Warn(
                    $"[RunStandardStandardize] PreserveRecorderFields failed (non-fatal): {ex.Message}");
                return outputJson;
            }
        }

        /// <summary>
        /// P-Fix-ExecutabilityContractGate: Re-inject positional descriptor fields
        /// (row_spec / column_spec / target_type) that the LLM may have stripped
        /// or reverted to a synthetic label during re-standardization.
        ///
        /// Background: harness (element_case_builder._build_rewritten_target)
        /// extracts positional words like "first row" / "last column" into
        /// structured row_spec/column_spec fields and clears the label (the DOM
        /// has no element whose text is literally "first row"). However:
        ///   - The Standardize LLM prompt schema does not list row_spec/
        ///     column_spec, so the LLM may silently drop them.
        ///   - The LLM may also "re-humanize" the intent by re-emitting
        ///     label="first row" (a synthetic phrase that won't match any DOM
        ///     text), causing the table executor to fail with
        ///     "Element is outside of the viewport" or "No row found".
        ///
        /// This method does TWO things (idempotent):
        ///   1. Source-preserve: when sourceJson (original harness TestStepComplete)
        ///      has row_spec/column_spec/target_type for a step_no, re-inject them
        ///      into output (only when output is missing them OR output has a
        ///      positional-phrase label that needs rewriting).
        ///   2. Label-rewrite: when output's label matches the positional
        ///      descriptor pattern ("first row", "last column", "second tab",
        ///      "3rd item", "6 row", ...), extract the positional word into
        ///      row_spec/column_spec, clear label, and set target.type to the
        ///      matching noun type (row/column/tab/menu_item). Only applies when
        ///      the corresponding spec field is not already set (idempotent).
        ///
        /// Spec: harness-executability-contract-gate/spec.md
        ///   — "row_spec survives through StandardizeTestStepsForRunStandardAsync"
        ///   — "label='first row' is rewritten to row_spec='first' at runtime"
        /// </summary>
        /// <param name="outputJson">LLM output JSON (after standardization). Required.</param>
        /// <param name="sourceJson">Original harness TestStepComplete JSON (with row_spec). May be null
        ///     (skips source-preserve, still applies label-rewrite).</param>
        /// <returns>Output JSON with positional descriptors preserved/rewritten; returns outputJson
        ///     unchanged on any parse error.</returns>
        public static string PreservePositionalDescriptorsThroughStandardization(
            string outputJson, string sourceJson)
        {
            if (string.IsNullOrEmpty(outputJson))
                return outputJson;

            try
            {
                /* Parse output steps */
                var outputObj = JObject.Parse(outputJson);
                var outputSteps = outputObj["steps"] as JArray;
                if (outputSteps == null || outputSteps.Count == 0)
                    return outputJson;

                /* Build source step_no → positional fields index (when source provided) */
                var sourceFieldsByStepNo = new Dictionary<int, (JToken RowSpec, JToken ColumnSpec, JToken TargetType)>();
                if (!string.IsNullOrEmpty(sourceJson))
                {
                    var sourceSteps = ExtractStepsArray(sourceJson);
                    if (sourceSteps != null)
                    {
                        foreach (var srcStep in sourceSteps)
                        {
                            var srcStepNo = srcStep?["step_no"]?.Value<int>() ?? 0;
                            if (srcStepNo == 0) continue;

                            /* Source fields may be at intent_hint root (flat) or nested
                             * in target.semantic_locator. Check both. */
                            var srcHint = ParseHintToken(srcStep?["intent_hint"]);
                            if (srcHint == null) continue;

                            JToken rowSpec = srcHint["row_spec"];
                            JToken columnSpec = srcHint["column_spec"];
                            JToken targetType = srcHint["target_type"];

                            var sem = srcHint["target"]?["semantic_locator"] as JObject;
                            if (sem != null)
                            {
                                rowSpec = rowSpec ?? sem["row_spec"];
                                columnSpec = columnSpec ?? sem["column_spec"];
                                var nestedTargetType = srcHint["target"]?["type"];
                                targetType = targetType ?? nestedTargetType;
                            }

                            if (rowSpec != null || columnSpec != null || targetType != null)
                            {
                                sourceFieldsByStepNo[srcStepNo] = (rowSpec, columnSpec, targetType);
                            }
                        }
                    }
                }

                int patchedCount = 0;
                foreach (var step in outputSteps)
                {
                    var stepNo = step?["step_no"]?.Value<int>() ?? 0;
                    if (stepNo == 0) continue;

                    var hint = step["intent_hint"] as JObject;
                    if (hint == null) continue;

                    /* Resolve the semantic_locator JObject (create if missing) */
                    var target = hint["target"] as JObject;
                    if (target == null)
                    {
                        target = new JObject();
                        hint["target"] = target;
                    }
                    var semLoc = target["semantic_locator"] as JObject;
                    if (semLoc == null)
                    {
                        semLoc = new JObject();
                        target["semantic_locator"] = semLoc;
                    }

                    bool patched = false;

                    /* ── Step 1: source-preserve (re-inject from harness source) ── */
                    if (sourceFieldsByStepNo.TryGetValue(stepNo, out var fields))
                    {
                        /* Re-inject row_spec when missing OR when label is a positional
                         * phrase (the LLM reverted structured intent to a synthetic label). */
                        var label = semLoc["label"]?.Value<string>();
                        bool labelIsPositional = !string.IsNullOrEmpty(label)
                            && PositionalDescriptorPattern.IsMatch(label.Trim());

                        if (fields.RowSpec != null
                            && (semLoc["row_spec"] == null || labelIsPositional))
                        {
                            semLoc["row_spec"] = fields.RowSpec.DeepClone();
                            if (labelIsPositional)
                            {
                                semLoc["label"] = null;
                            }
                            patched = true;
                        }
                        if (fields.ColumnSpec != null
                            && (semLoc["column_spec"] == null || labelIsPositional))
                        {
                            semLoc["column_spec"] = fields.ColumnSpec.DeepClone();
                            if (labelIsPositional)
                            {
                                semLoc["label"] = null;
                            }
                            patched = true;
                        }
                        if (fields.TargetType != null && target["type"] == null)
                        {
                            target["type"] = fields.TargetType.DeepClone();
                            patched = true;
                        }
                    }

                    /* ── Step 2: label-rewrite (positional phrase → structured fields) ── */
                    var currentLabel = semLoc["label"]?.Value<string>();
                    if (!string.IsNullOrEmpty(currentLabel))
                    {
                        var m = PositionalDescriptorPattern.Match(currentLabel.Trim());
                        if (m.Success)
                        {
                            string word = m.Groups[1].Value.ToLowerInvariant();
                            string suffix = m.Groups[2].Value;
                            if (!string.IsNullOrEmpty(suffix))
                                word = word + suffix.ToLowerInvariant();
                            string noun = m.Groups[3].Value.ToLowerInvariant();

                            string specValue;
                            if (!PositionalOrdinalMap.TryGetValue(word, out specValue))
                            {
                                /* Numeric position (e.g. "6", "10") -> "N" (schema catch-all) */
                                specValue = "N";
                            }

                            if (noun == "column")
                            {
                                if (semLoc["column_spec"] == null)
                                {
                                    semLoc["column_spec"] = specValue;
                                    semLoc["label"] = null;
                                    if (target["type"] == null)
                                        target["type"] = "column";
                                    patched = true;
                                }
                            }
                            else
                            {
                                /* row / tab / item reuse row_spec per Standardize prompt table */
                                if (semLoc["row_spec"] == null)
                                {
                                    semLoc["row_spec"] = specValue;
                                    semLoc["label"] = null;
                                    if (target["type"] == null)
                                    {
                                        target["type"] = PositionalNounToTargetTypeMap.TryGetValue(
                                            noun, out var tt) ? tt : "row";
                                    }
                                    patched = true;
                                }
                            }
                        }
                    }

                    if (patched) patchedCount++;
                }

                if (patchedCount > 0)
                {
                    LogHelper.Info(
                        $"[RunStandardStandardize] PreservePositionalDescriptors: re-injected/rewrote " +
                        $"{patchedCount} step(s) with row_spec/column_spec/target_type " +
                        $"that LLM dropped or reverted to synthetic label");
                    return outputObj.ToString(Formatting.None);
                }

                return outputJson;
            }
            catch (Exception ex)
            {
                /* Non-fatal: if preservation fails, return original output (LLM output is still valid) */
                LogHelper.Warn(
                    $"[RunStandardStandardize] PreservePositionalDescriptors failed (non-fatal): {ex.Message}");
                return outputJson;
            }
        }

        /// <summary>
        /// Regex matching positional descriptor phrases: "first row", "last column",
        /// "second tab", "3rd item", "6 row", etc. Group 1 = positional word/number,
        /// Group 2 = optional ordinal suffix (st/nd/rd/th), Group 3 = noun (row/column/tab/item).
        /// Mirrors intent_models._POSITIONAL_DESCRIPTOR_PATTERN and
        /// element_case_builder.POSITIONAL_DESCRIPTOR_REGEX.
        ///
        /// P-Fix-ExecutabilityContractGate: made internal so OrchestratorStepExecutor
        /// .InjectPositionalDescriptorFromHint can reuse (mirrors the same pattern
        /// applied in PreservePositionalDescriptorsThroughStandardization above).
        /// </summary>
        internal static readonly Regex PositionalDescriptorPattern = new Regex(
            @"^(first|last|second|third|fourth|fifth|\d+)(st|nd|rd|th)?\s+(row|column|tab|item)$",
            RegexOptions.IgnoreCase | RegexOptions.Compiled);

        /// <summary>
        /// Map ordinal strings (lowercase) to schema row_spec/column_spec literals.
        /// Numeric positions not in this map map to "N" at call site.
        /// </summary>
        internal static readonly Dictionary<string, string> PositionalOrdinalMap = new Dictionary<string, string>
        {
            {"first","first"},{"second","second"},{"third","third"},
            {"fourth","fourth"},{"fifth","fifth"},{"last","last"},
            {"1st","first"},{"2nd","second"},{"3rd","third"},
            {"4th","fourth"},{"5th","fifth"},
        };

        /// <summary>
        /// Map positional noun -> target.type (per Standardize prompt rewrite table).
        /// </summary>
        internal static readonly Dictionary<string, string> PositionalNounToTargetTypeMap = new Dictionary<string, string>
        {
            {"row","row"},{"column","column"},{"tab","tab"},{"item","menu_item"},
        };

        /// <summary>
        /// P-Fix-EmptyIntentHint: Validate that standardized steps have content.
        /// Returns list of step_no values where action is empty OR intent_hint is
        /// missing all key fields (action/label/value/context). These steps will
        /// fail at execution time and pollute CapabilityGap with false gaps.
        /// Reference: Case 失败诊断 SOP感想 #5
        /// </summary>
        /// <param name="outputJson">Standardized output JSON</param>
        /// <returns>List of "step_no" strings for steps with empty action/intent_hint. Null on parse error.</returns>
        private static List<string> ValidateStandardizedStepsHaveContent(string outputJson)
        {
            if (string.IsNullOrEmpty(outputJson)) return null;
            try
            {
                var steps = ExtractStepsArray(outputJson);
                if (steps == null || steps.Count == 0) return null;

                var emptySteps = new List<string>();
                foreach (var step in steps)
                {
                    var stepNo = step?["step_no"]?.Value<int>() ?? 0;
                    if (stepNo == 0) continue;

                    /* Check 1: action text must not be empty */
                    var action = step?["action"]?.Value<string>();
                    if (string.IsNullOrWhiteSpace(action))
                    {
                        emptySteps.Add($"Step{stepNo}(empty action)");
                        continue;
                    }

                    /* Check 2: intent_hint must have at least one of action/label/value.
                     * If intent_hint is missing entirely, LLM routing will handle it.
                     * But if intent_hint exists but all key fields are empty, flag it. */
                    var intentHint = step?["intent_hint"] as JObject;
                    if (intentHint != null)
                    {
                        var hintAction = intentHint["action"]?.Value<string>();
                        var hintLabel = intentHint["label"]?.Value<string>();
                        var hintValue = intentHint["value"]?.Value<string>();
                        var hintContext = intentHint["context"]?.Value<string>();

                        if (string.IsNullOrWhiteSpace(hintAction) &&
                            string.IsNullOrWhiteSpace(hintLabel) &&
                            string.IsNullOrWhiteSpace(hintValue) &&
                            string.IsNullOrWhiteSpace(hintContext))
                        {
                            emptySteps.Add($"Step{stepNo}(empty intent_hint)");
                        }
                    }
                }
                return emptySteps;
            }
            catch
            {
                return null;
            }
        }

        /// <summary>
        /// Extracts the "steps" JArray from a TestStepComplete JSON.
        /// Accepts both {"steps":[...]} object format and [...] array format.
        /// Returns null if the JSON cannot be parsed or has no steps array.
        /// </summary>
        private static JArray ExtractStepsArray(string json)
        {
            if (string.IsNullOrEmpty(json)) return null;
            try
            {
                var trimmed = json.Trim();
                var token = JToken.Parse(trimmed);
                if (token is JArray arr) return arr;
                if (token is JObject obj)
                {
                    return obj["steps"] as JArray;
                }
                return null;
            }
            catch
            {
                return null;
            }
        }

        /// <summary>
        /// P-Fix-HarnessFastPath (2026-07-30): Detect harness-generated cases by
        /// presence of lockedStepScript OR mcpToolCallName in any step.
        ///
        /// Harness case_importer.py emits TestStepComplete JSON with:
        ///   - lockedStepScript (base64-encoded Python for project-switch step)
        ///   - mcpToolCallName + useMcpToolCall (hint to LLM Router for project-switch MCP tool)
        ///   - intent_hint (already populated with correct action + label)
        ///
        /// The LLM standardize prompt strips these fields and regenerates intent_hint
        /// with WRONG labels (e.g., label="project selector" instead of "Testing Coworker").
        /// When this method returns true, the caller should skip LLM standardize entirely
        /// and return the input as-is to preserve the case_importer's work.
        ///
        /// Returns true if ANY step has non-empty lockedStepScript OR mcpToolCallName.
        /// Returns false for normal cases (raw action text, no locked script, no MCP tool call).
        /// </summary>
        private static bool HasHarnessLockedScriptOrMcpToolCall(string decodedInputJson)
        {
            if (string.IsNullOrEmpty(decodedInputJson)) return false;
            try
            {
                var steps = ExtractStepsArray(decodedInputJson);
                if (steps == null || steps.Count == 0) return false;

                foreach (var step in steps)
                {
                    if (!(step is JObject stepObj)) continue;

                    var lockedScript = stepObj["lockedStepScript"]?.Value<string>();
                    if (!string.IsNullOrEmpty(lockedScript)) return true;

                    var mcpToolCallName = stepObj["mcpToolCallName"]?.Value<string>();
                    if (!string.IsNullOrEmpty(mcpToolCallName)) return true;

                    var useMcpToolCallToken = stepObj["useMcpToolCall"];
                    if (useMcpToolCallToken != null
                        && useMcpToolCallToken.Type != JTokenType.Null
                        && useMcpToolCallToken.Value<int>() == 1)
                    {
                        return true;
                    }
                }
                return false;
            }
            catch
            {
                return false;
            }
        }

        /// <summary>
        /// Parse a hint token that may be either a JSON string or a JObject.
        /// The MCP recorder stores IntentHint as a JSON STRING (e.g.
        /// "{\"action\":\"click\",\"target\":{...}}"), while the standardize
        /// pass stores intent_hint as a nested JObject. This helper unifies
        /// both cases — returns the parsed JObject, or null on any error.
        /// Spec: recorder-selector-first-location/spec.md
        /// </summary>
        private static JObject ParseHintToken(JToken token)
        {
            if (token == null) return null;
            if (token is JObject jo) return jo;
            if (token.Type == JTokenType.String)
            {
                var s = token.Value<string>();
                if (string.IsNullOrWhiteSpace(s)) return null;
                try { return JObject.Parse(s); }
                catch { return null; }
            }
            return null;
        }

        /// <summary>
        /// 验证标准化后的步骤数 >= 原始输入步骤数
        /// 防止 OpenAI 删除导航/等待/悬停等步骤
        /// </summary>
        private static (bool IsValid, string ErrorMessage, int OutputCount, int InputCount)
            ValidateStepCount(string standardizedStepsBase64, string rawTestCaseDetail)
        {
            /* 解析标准化输出步骤数 */
            int outputCount = 0;
            try
            {
                var decoded = SecurityHelper.IsBase64String(standardizedStepsBase64)
                    ? SecurityHelper.Base64Decoded(standardizedStepsBase64)
                    : standardizedStepsBase64;
                var obj = JObject.Parse(decoded);
                var steps = obj["steps"] as JArray;
                outputCount = steps?.Count ?? 0;
            }
            catch (Exception ex)
            {
                return (false, $"Failed to parse standardized steps: {ex.Message}", 0, 0);
            }

            /* 统计原始输入步骤数（按行号匹配 "1.", "2.", "3." 等开头的行） */
            int inputCount = 0;
            if (!string.IsNullOrWhiteSpace(rawTestCaseDetail))
            {
                var lines = rawTestCaseDetail.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
                foreach (var line in lines)
                {
                    var trimmed = line.Trim();
                    if (System.Text.RegularExpressions.Regex.IsMatch(
                        trimmed, @"^\d+\.\s"))
                    {
                        inputCount++;
                    }
                }
            }

            /* 如果无法解析原始步骤数，跳过验证 */
            if (inputCount == 0)
            {
                return (true, "", outputCount, inputCount);
            }

            if (outputCount < inputCount)
            {
                return (false,
                    $"Step count validation failed: output has {outputCount} steps, " +
                    $"but input has {inputCount} steps. " +
                    $"OpenAI deleted {inputCount - outputCount} steps. " +
                    $"Standardization result rejected, keeping existing TestStepComplete.",
                    outputCount, inputCount);
            }

            return (true, "", outputCount, inputCount);
        }

        /// <summary>
        /// 根据 projectId 获取项目名称，用于标准化时路由到正确的知识库
        /// </summary>
        private static async Task<string> GetProjectNameForStandardize(long projectId)
        {
            try
            {
                var projectBll = new ProjectBLL();
                var result = await projectBll.GetEntity(projectId);
                return result?.Data?.Name ?? "OneForma";
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[StandardizeViaOpenAi] failed to get project name for projectId={projectId}: {ex.Message}");
                return "OneForma";
            }
        }

        private static string TryRepairJson(string raw)
        {
            if (string.IsNullOrEmpty(raw))
                return raw;

            var attempts = new List<Func<string, string>>
            {
                input =>
                {
                    var first = input.IndexOf('{');
                    var last = input.LastIndexOf('}');
                    if (first >= 0 && last >= 0 && last > first)
                        return input.Substring(first, last - first + 1);
                    return input;
                },
                input =>
                {
                    try
                    {
                        var trimmed = input.Trim();
                        if (trimmed.EndsWith(","))
                            trimmed = trimmed.Substring(0, trimmed.Length - 1);
                        var json = JsonConvert.DeserializeObject(trimmed).ToString();
                        return json;
                    }
                    catch { return input; }
                },
                input =>
                {
                    var sb = new StringBuilder();
                    foreach (var c in input)
                    {
                        if (char.IsControl(c) && c != '\n' && c != '\r' && c != '\t')
                            continue;
                        sb.Append(c);
                    }
                    return sb.ToString();
                },
                input =>
                {
                    var fixedInput = input.Replace('\u2019', '\'').Replace('\u2018', '\'');
                    fixedInput = fixedInput.Replace('\u201C', '"').Replace('\u201D', '"');
                    fixedInput = fixedInput.Replace('\u2013', '-').Replace('\u2014', '-');
                    return fixedInput;
                },
                input =>
                {
                    try
                    {
                        var obj = JObject.Parse(input);
                        foreach (var prop in obj.Properties())
                        {
                            if (prop.Value.Type == JTokenType.String)
                            {
                                var val = prop.Value.Value<string>();
                                if (val != null && val.Contains('"') && !val.Contains("\\\""))
                                {
                                    prop.Value = val.Replace("\"", "\\\"");
                                }
                            }
                        }
                        return obj.ToString();
                    }
                    catch { return input; }
                }
            };

            foreach (var attempt in attempts)
            {
                try
                {
                    var repaired = attempt(raw);
                    if (!string.IsNullOrEmpty(repaired) && repaired != raw)
                    {
                        LogHelper.Info($"[JsonRepair] Strategy succeeded, repaired length={repaired.Length}");
                        return repaired;
                    }
                }
                catch { continue; }
            }
            return raw;
        }

        public void Dispose()
        {
            _orchestrator?.Dispose();
        }

        /// <summary>
        /// 检查 TestStepComplete 是否已经是标准化JSON。
        /// 用真正的JSON解析替代格式启发式（StartsWith("{")），
        /// 支持 {"steps":[...]}, [{...}], Base64编码等所有格式。
        /// </summary>
        internal static bool CheckTestStepCompleteIsStandardized(string testStepComplete)
        {
            if (string.IsNullOrEmpty(testStepComplete))
                return false;

            try
            {
                var decoded = SecurityHelper.IsBase64String(testStepComplete)
                    ? SecurityHelper.Base64Decoded(testStepComplete)
                    : testStepComplete;

                if (string.IsNullOrEmpty(decoded))
                    return false;

                var trimmed = decoded.Trim();
                if (trimmed.Length == 0)
                    return false;

                // P-Fix-PatternA: Must have a "steps" array (or be a JArray) to be considered standardized.
                // Previously returned true for ANY valid JSON (e.g., {}, {"foo":"bar"}),
                // causing ParseStandardizedSteps to return 0 steps → "Unknown failure".
                var token = JToken.Parse(trimmed);
                if (token == null) return false;
                if (token is Newtonsoft.Json.Linq.JArray arr) return arr.Count > 0;
                if (token is Newtonsoft.Json.Linq.JObject obj)
                {
                    var stepsToken = obj["steps"];
                    if (stepsToken is Newtonsoft.Json.Linq.JArray stepsArr) return stepsArr.Count > 0;
                    return false;
                }
                return false;
            }
            catch (JsonReaderException)
            {
                return false;
            }
        }

        /// <summary>
        /// Task 2.2: Check if TestStepComplete is an import-time prebuild placeholder.
        /// case_importer.build_test_step_complete() sets source="import_prebuild"
        /// to indicate the TSC was built at import time WITHOUT harness standardization.
        /// The orchestrator must treat such TSC as "needs re-standardization" even
        /// when the case is FRESH (BaseModifyTime <= IntentHintObtainedAt).
        /// Once the harness standardize stage runs (batch_standardizer), it
        /// overwrites the TSC with source="harness_standardize".
        /// </summary>
        internal static bool IsTscPrebuildPlaceholder(string testStepComplete)
        {
            if (string.IsNullOrEmpty(testStepComplete))
                return false;

            try
            {
                var decoded = SecurityHelper.IsBase64String(testStepComplete)
                    ? SecurityHelper.Base64Decoded(testStepComplete)
                    : testStepComplete;

                if (string.IsNullOrEmpty(decoded))
                    return false;

                var token = JToken.Parse(decoded.Trim());
                if (token is JObject obj)
                {
                    var source = obj["source"]?.ToString();
                    return source == "import_prebuild";
                }
                return false;
            }
            catch
            {
                return false;
            }
        }

        /// <summary>
        /// P-Fix-EmptyTscStandardModeGate (2026-09-25): centralize the
        /// needsStandardization trigger so an EMPTY TSC is gated in EVERY run
        /// mode. Previously needsStandardization was gated on runMode=="start"
        /// or import_prebuild placeholder only — standard/lock mode batch runs
        /// with EMPTY TestStepComplete fell straight through to
        /// CaseExecutionOrchestrator's "not standardized JSON" early-fail
        /// without ever triggering Task 15.2 harness delegation.
        /// Evidence: batch 8b1c117c, 17 cases (15 standard + 2 lock), all with
        /// TSC=EMPTY + IntentHintObtainedAt=NULL (never harness-standardized,
        /// not even a prebuild placeholder), while the 40 lock control cases
        /// with non-empty TSC all executed. With this gate, empty-TSC cases
        /// route into harness delegation (same as prebuild/stale cases); if
        /// the harness fails they abort with the honest "harness_not_run"
        /// error instead of the misleading "not standardized JSON".
        /// Whitespace-only TSC counts as empty — matches
        /// CheckTestStepCompleteIsStandardized (Trim check).
        /// </summary>
        internal static bool ComputeNeedsStandardization(string runMode, string testStepComplete)
        {
            return runMode == "start"
                || IsTscPrebuildPlaceholder(testStepComplete)
                || string.IsNullOrWhiteSpace(testStepComplete);
        }
    }

    public class OrchestratorEngineResult
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long RunHistoryId { get; set; }
        public string RunGuid { get; set; }
        public bool Success { get; set; }
        public string ErrorMessage { get; set; }
        public int TotalSteps { get; set; }
        public int PassedSteps { get; set; }
        public int FailedSteps { get; set; }
        public int SkippedSteps { get; set; }
    }

    /// <summary>
    /// OpenAI 标准化结果
    /// </summary>
    public class StandardizeResult
    {
        public bool Success { get; set; }
        public string ErrorMessage { get; set; }
        public string StandardizedSteps { get; set; }
    }
}
