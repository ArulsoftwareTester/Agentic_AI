using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright.VariableReplacement;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Orchestrator 阶段执行器 - 负责测试用例执行的四个阶段
    /// Phase1: 解析标准化步骤（所有路由共用，标准化已在 Engine 层完成）
    /// Phase2: 登录（MCP login 工具，URL 自动路由）
    /// Phase3: 逐步骤执行（MCP + OpenAI 判断）
    /// Phase4: 关闭浏览器
    /// </summary>
    internal class OrchestratorPhaseExecutor
    {
        private readonly OrchestratorOpenAiService _openAiService;
        private readonly OrchestratorMcpService _mcpService;
        private readonly OrchestratorResultService _resultService;
        private readonly OrchestratorStepExecutor _stepExecutor;
        private readonly DebugInfoBLL _debugBll;
        /* Task 8: IntentHint loader (db vs legacy_llm). When non-null and flag=db,
         * Phase1 applies DB IntentHints onto each TestStep.IntentHint after parsing.
         * Downstream consumers (PrefetchLayer1Router / IntentDirect / VerifyIntentBuilder)
         * transparently read DB data via step.ParsedIntentHint. */
        private readonly IntentHintLoader _intentHintLoader;

        public OrchestratorPhaseExecutor(
            OrchestratorOpenAiService openAiService,
            OrchestratorMcpService mcpService,
            OrchestratorResultService resultService,
            ExecutionTraceBLL executionTraceBll,
            DebugInfoBLL debugBll = null,
            string webApiBaseUrl = null,
            IntentHintLoader intentHintLoader = null)
        {
            _openAiService = openAiService;
            _mcpService = mcpService;
            _resultService = resultService;
            _debugBll = debugBll ?? new DebugInfoBLL();
            _stepExecutor = new OrchestratorStepExecutor(
                mcpService, openAiService, resultService, executionTraceBll, _debugBll,
                webApiBaseUrl);
            _intentHintLoader = intentHintLoader;
        }

        /// <summary>
        /// v3.0: 注入录制基础设施（"Run with Recording" 模式）。
        /// 由 CaseExecutionOrchestrator 在录制模式下调用，委托给 OrchestratorStepExecutor。
        /// 不调用此方法 → 录制禁用（向后兼容标准 Run From Start）。
        /// Spec: interactive-case-recorder/spec.md §5 MODIFIED Requirements
        /// </summary>
        public void SetRecordingInfrastructure(
            RecordingWaiter waiter,
            RecordingCoordinator coordinator,
            bool enableRecording = true)
        {
            _stepExecutor.SetRecordingInfrastructure(waiter, coordinator, enableRecording);
        }

        /// <summary>
        /// Phase1: 标准化测试步骤（AIRoute / AIWithLockedRoute 使用）
        /// 调用 OpenAI 将自然语言测试步骤转换为结构化 JSON
        ///
        /// 知识库注入: 根据 projectName 动态加载对应项目的页面知识库
        ///   "oneforma" → 硬编码知识库 (OneFormaKnowledgeProvider)
        ///   其他项目   → 数据库知识库 (DatabaseKnowledgeProvider)
        /// </summary>
        public async Task<List<TestStep>> Phase1_StandardizeAsync(
            string runGuid, long suiteId, long testCaseId,
            string testStepComplete, CancellationToken cancellationToken,
            ExecutionTraceBLL executionTraceBll,
            string projectName = null, long projectId = 0)
        {
            var standardizeStart = DateTime.Now;

            /* 传入 projectName + projectId，让 OpenAiService 动态加载对应项目的知识库 */
            string standardizedJson = await _openAiService.StandardizeTestSteps(
                testStepComplete, cancellationToken,
                projectName: projectName, projectId: projectId);
            var steps = OrchestratorStepParser.ParseStandardizedSteps(standardizedJson);

            // P0: 项目级 IntentHint 覆写（在 LLM 推断之后，路由之前）
            // 不污染共通 prompt，避免 OneForma 特例影响 Flow/centrifuge_pricing
            try
            {
                var overrideBll = new ProjectIntentHintOverrideBLL();
                await overrideBll.ApplyOverridesAsync(steps, projectId);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[PhaseExecutor] IntentHintOverride failed (projectId={projectId}): {ex.Message}");
                // 覆写失败不影响主流程，原 LLM 推断结果保持不变
            }

            await executionTraceBll.WriteTraceAsync(
                runGuid, suiteId, testCaseId,
                "Phase1_Standardize", "Success",
                startTime: standardizeStart, endTime: DateTime.Now,
                outputSnapshot: JsonConvert.SerializeObject(new
                {
                    stepCount = steps.Count,
                    rawOutput = standardizedJson.Length > 500
                        ? standardizedJson.Substring(0, 500) : standardizedJson
                }));

            LogHelper.Info(
                $"[PhaseExecutor] runGuid={runGuid}, standardization completed, {steps.Count} steps");
            return steps;
        }

        /// <summary>
        /// Phase1: 解析标准化步骤（所有路由共用）
        /// 标准化已在 OrchestratorEngine 层完成（RunFromStart 调 OpenAI，其他模式用已有缓存），
        /// 此方法仅负责将 testStepComplete（Base64 编码的 JSON）解析为 List<TestStep>。
        /// 无论 LockRoute / AIRoute / AIWithLockedRoute，都走此方法。
        ///
        /// P1-NVR: 在解析后立即应用项目级 IntentHintOverride 规则（projectId > 0 时）。
        ///          这确保 RunFromStart 模式（不调用 Phase1_StandardizeAsync）也能注入
        ///          wait_navigation 等 NVR 配置，避免导航型按钮点击未生效被误判。
        /// </summary>
        public async Task<List<TestStep>> Phase1_ParseStandardizedStepsAsync(
            string runGuid, long suiteId, long testCaseId,
            string testStepComplete, ExecutionTraceBLL executionTraceBll,
            bool stripLockedScript = false, long projectId = 0)
        {
            var parseStart = DateTime.Now;

            /* testStepComplete 是 Base64 编码的 JSON，内含 steps 数组。
               每个 step 可能包含 lockedStepScript 字段（LockRoute 模式）或为空（AIRoute 模式）。
               直接解析，不走 OpenAI 标准化（标准化已在 Engine 层完成）。
               P0: stripLockedScript=true (RunFromStart) forces LockedStepScript to empty,
               providing defense-in-depth even if JSON contains stale lockedStepScript. */
            var steps = OrchestratorStepParser.ParseStandardizedSteps(
                SecurityHelper.IsBase64String(testStepComplete)
                    ? SecurityHelper.Base64Decoded(testStepComplete)
                    : testStepComplete,
                stripLockedScript);

            /* Task 8 SubTask 8.3/8.4/8.5 (A3/A4/A7): Apply DB IntentHints onto parsed
             * steps BEFORE P1-NVR overrides.
             *
             * Why before P1-NVR: DB IntentHint is the harness-generated "single source
             * of truth" (Spec: TestCaseEntity.IntentHints). P1-NVR is project-level
             * fine-tuning (context/target_type/wait_navigation overrides). Applying
             * DB first then P1-NVR means project overrides layer on top of the harness
             * base — matching the pre-Task-8 semantic where LLM standardize runs first
             * (producing base intent_hint) and P1-NVR overrides on top.
             *
             * Behavior by feature flag:
             *   - legacy_llm (default): IntentHintLoader logs "Source=legacy_llm" and
             *     returns without touching step.IntentHint. P1-NVR then applies on top
             *     of the LLM-standardized IntentHint (parsed from TestStepComplete JSON)
             *     — current behavior preserved, fully backward-compatible.
             *   - db: IntentHintLoader overrides each step.IntentHint with the DB-persisted
             *     Target JSON. P1-NVR then applies on top. Downstream consumers
             *     (PrefetchLayer1Router / IntentDirect / VerifyIntentBuilder) transparently
             *     read DB data via step.ParsedIntentHint (which reads step.IntentHint).
             *
             * RecordIntentHint is NEVER touched here — recorder data is immutable.
             * See IntentHintLoader.cs for the full source-decision contract. */
            if (_intentHintLoader != null)
            {
                try
                {
                    /* Bug E fix: Build a variable replacer so IntentHintLoader can
                     * resolve {timestamp} / {random} / user variables in the DB
                     * IntentHints after overwriting step.IntentHint.
                     *
                     * Why load variables here (Phase1) when ReplaceVariablesAsync
                     * already loads them later: ReplaceVariablesAsync operates on
                     * the testStepComplete STRING (sent to MCP), but the steps list
                     * used by the orchestrator's IntentDirect path is separate.
                     * IntentHintLoader overwrites step.IntentHint with DB data that
                     * was never variable-replaced (populated at harness time).
                     * Without this replacer, IntentDirect/PrefetchLayer1Router read
                     * literal {timestamp} in intent_hint.value. */
                    Func<string, string> intentHintVariableReplacer = null;
                    try
                    {
                        var phase1Variables = await new TestCaseVariableService()
                            .GetByTestCaseId(testCaseId, suiteId);
                        var phase1Replacer = new UnifiedExecutionVariableReplacer();
                        var phase1VarList = phase1Variables?.ToList();
                        intentHintVariableReplacer = json =>
                            phase1Replacer.ReplaceAll(json, phase1VarList, null);
                    }
                    catch (Exception varLoadEx)
                    {
                        /* Variable loading failure is non-fatal — IntentHintLoader
                         * will apply DB IntentHints without variable replacement
                         * (same as pre-fix behavior, no regression). */
                        LogHelper.Warn(
                            $"[PhaseExecutor] runGuid={runGuid}, variable load for " +
                            $"IntentHint replacement failed (case_id={testCaseId}): " +
                            $"{varLoadEx.Message}");
                    }

                    var source = await _intentHintLoader.ApplyDbIntentHintsAsync(
                        steps, testCaseId, intentHintVariableReplacer);
                    LogHelper.Info(
                        $"[PhaseExecutor] runGuid={runGuid}, IntentHint source={source} " +
                        $"(case_id={testCaseId}, stepCount={steps.Count})");
                }
                catch (Exception ex)
                {
                    /* DB IntentHint load failure must not break case execution.
                     * Fall back to whatever IntentHint was parsed from TestStepComplete
                     * JSON (may be empty in db mode for legacy cases — caller's
                     * downstream LLM fallback handles that). */
                    LogHelper.Warn(
                        $"[PhaseExecutor] runGuid={runGuid}, IntentHintLoader failed " +
                        $"(case_id={testCaseId}): {ex.Message}");
                }
            }

            /* P1-NVR: 项目级 IntentHint 覆写（解析后立即应用）
               修复 RunFromStart 模式下 ApplyOverridesAsync 未被调用的 bug
               原因: RunFromStart 在 API 入口预标准化并缓存，Phase1 仅做 parse，
                     原 ApplyOverridesAsync 只在 Phase1_StandardizeAsync 中调用，导致规则失效。 */
            if (projectId > 0)
            {
                try
                {
                    var overrideBll = new ProjectIntentHintOverrideBLL();
                    await overrideBll.ApplyOverridesAsync(steps, projectId);
                    LogHelper.Info(
                        $"[PhaseExecutor] runGuid={runGuid}, IntentHintOverride applied " +
                        $"(projectId={projectId}, stepCount={steps.Count})");
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[PhaseExecutor] runGuid={runGuid}, IntentHintOverride failed " +
                        $"(projectId={projectId}): {ex.Message}");
                    /* 覆写失败不影响主流程 */
                }
            }

            await executionTraceBll.WriteTraceAsync(
                runGuid, suiteId, testCaseId,
                "Phase1_ParseSteps", "Success",
                startTime: parseStart, endTime: DateTime.Now,
                outputSnapshot: JsonConvert.SerializeObject(new
                {
                    stepCount = steps.Count,
                    projectId,
                    note = "Parsed standardized steps (all routes share this parser)"
                }));

            LogHelper.Info(
                $"[PhaseExecutor] runGuid={runGuid}, parsed {steps.Count} standardized steps");

            /* DEBUG: 打印每个步骤的锁定脚本和 MCP 工具信息 */
            foreach (var step in steps)
            {
                LogHelper.Debug(
                    $"[PhaseExecutor] runGuid={runGuid}, StepNo={step.StepNo}, " +
                    $"Action={step.Action}, " +
                    $"HasLockedScript={!string.IsNullOrEmpty(step.LockedStepScript)}, " +
                    $"McpToolCallName={step.McpToolCallName}, " +
                    $"UseMcpToolCall={step.UseMcpToolCall}");
            }

            /* P-Fix-HostPlaceholder-V3: {{host}} restoration moved to PopulateLockedStepScriptsAsync.
             * This method (Phase1_ParseStandardizedStepsAsync) runs BEFORE locked scripts are
             * loaded — step.LockedStepScript is always empty here. PopulateLockedStepScriptsAsync
             * is the correct place: it loads locked scripts from DB and (V3) decodes Base64 →
             * checks for {{host}} → replaces → re-encodes before injecting into the step JSON. */

            return steps;
        }

        /// <summary>
        /// 变量替换 - 在标准化之后、登录之前执行
        /// LockRoute: 仅替换锁定脚本中的变量 + 校验
        /// AIWithLockedRoute: 替换锁定脚本变量 + 统一变量替换 + 注入锁定脚本
        /// AIRoute: 统一变量替换
        /// </summary>
        public async Task<string> ReplaceVariablesAsync(
            string runGuid, long suiteId, long testCaseId,
            string testStepComplete, RouteType routeType,
            HashSet<int> lockedStepNos, ExecutionTraceBLL executionTraceBll)
        {
            var replaceStart = DateTime.Now;

            try
            {
                /* --- LockRoute: 仅替换锁定脚本中的变量，并校验是否有未解析的占位符 --- */
                if (routeType == RouteType.LockRoute)
                {
                    var lockVarReplaceService = new LockVariableReplacementService(
                        new LockTestCaseQueryBLL(),
                        new TestCaseVariableService(),
                        BuiltinVariableManager.Instance);

                    await lockVarReplaceService.ReplaceVariablesInLockScriptsAsync(
                        testCaseId, suiteId, runGuid);

                    var validation = await lockVarReplaceService.ValidateReplacedVariablesAsync(
                        testCaseId, suiteId);
                    if (!validation.IsSuccess)
                    {
                        LogHelper.Warn(
                            $"[PhaseExecutor] Lock script variable validation warning: TestCaseId={testCaseId}, {validation.Message}");
                        await executionTraceBll.WriteTraceAsync(
                            runGuid, suiteId, testCaseId,
                            "ReplaceVariables_LockValidation", "Warning",
                            startTime: replaceStart, endTime: DateTime.Now,
                            errorMessage: validation.Message);
                        try
                        {
                            await _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                            {
                                new DebugInfoEntry
                                {
                                    Category = "Variable",
                                    Severity = (int)DebugInfoSeverity.Warn,
                                    Message = $"Lock variable validation warning: {validation.Message}",
                                    Detail = validation.Message,
                                    TestCaseId = testCaseId,
                                    Suggestion = "Check variable definitions and provider case outputs"
                                }
                            }, runGuid);
                        }
                        catch { }
                        /* 不中止执行，继续走 Orchestrator 流程，让 MCP 执行时自行处理变量 */
                    }
                    else
                    {
                        await executionTraceBll.WriteTraceAsync(
                            runGuid, suiteId, testCaseId,
                            "ReplaceVariables_LockRoute", "Success",
                            startTime: replaceStart, endTime: DateTime.Now);
                    }

                    testStepComplete = await PopulateLockedStepScriptsAsync(
                        testStepComplete, testCaseId, suiteId, runGuid);

                    /* P-Fix-LockRouteBuiltinVar: Replace builtin/user variables in step.Action text.
                     * Previously LockRoute only replaced variables inside locked scripts (via
                     * LockVariableReplacementService), leaving {random}/{timestamp}/{userVar}
                     * in step.Action text unreplaced. Non-locked steps (LLM-routed) then received
                     * raw placeholders like "Fill {random} into..." → MCP tried to fill literal
                     * "{random}" → step failed. AIRoute already did this via UnifiedExecutionVariableReplacer;
                     * LockRoute was missing it.
                     * Evidence: runGuid=28d5e1b7 Step6 "Fill {random} into..." failed;
                     *           runGuid=f72f6831 Step6 "Fill 76063 into..." passed (AIRoute). */
                    try
                    {
                        var lockRouteVariables = await new TestCaseVariableService().GetByTestCaseId(testCaseId, suiteId);
                        bool isBase64Lock = SecurityHelper.IsBase64String(testStepComplete);
                        string decodedLock = isBase64Lock
                            ? SecurityHelper.Base64Decoded(testStepComplete)
                            : testStepComplete;

                        var lockRouteReplacer = new UnifiedExecutionVariableReplacer();
                        string replacedLock = lockRouteReplacer.ReplaceAll(
                            decodedLock,
                            lockRouteVariables?.ToList(),
                            null);

                        bool lockRouteChanged = replacedLock != decodedLock;
                        testStepComplete = isBase64Lock
                            ? SecurityHelper.Base64Encoded(replacedLock)
                            : replacedLock;

                        LogHelper.Info(
                            $"[PhaseExecutor] LockRoute variable replacement: TestCaseId={testCaseId}, " +
                            $"changed={lockRouteChanged}, variableCount={lockRouteVariables?.Count ?? 0}");
                    }
                    catch (Exception lockRouteVarEx)
                    {
                        LogHelper.Warn(
                            $"[PhaseExecutor] LockRoute variable replacement failed (non-fatal): " +
                            $"TestCaseId={testCaseId}, {lockRouteVarEx.Message}");
                        /* Non-fatal: locked scripts already have variables replaced,
                         * only step.Action text for LLM-routed steps would be affected */
                    }

                    return testStepComplete;
                }

                /* --- AIRoute / AIWithLockedRoute: 统一变量替换 --- */
                var testCaseVariableService = new TestCaseVariableService();
                var variables = await testCaseVariableService.GetByTestCaseId(testCaseId, suiteId);

                if (variables == null || string.IsNullOrEmpty(runGuid))
                {
                    await executionTraceBll.WriteTraceAsync(
                        runGuid, suiteId, testCaseId,
                        "ReplaceVariables", "Skipped",
                        startTime: replaceStart, endTime: DateTime.Now,
                        outputSnapshot: "No variables or RunGuid is empty, skipping replacement");
                    return testStepComplete;
                }

                /* 解码 → 替换 → 重新编码 */
                bool isBase64 = SecurityHelper.IsBase64String(testStepComplete);
                string decoded = isBase64
                    ? SecurityHelper.Base64Decoded(testStepComplete)
                    : testStepComplete;

                var unifiedReplacer = new UnifiedExecutionVariableReplacer();
                string replaced = unifiedReplacer.ReplaceAll(decoded, variables.ToList(), null);
                string result = isBase64 ? SecurityHelper.Base64Encoded(replaced) : replaced;

                /* --- AIWithLockedRoute: 额外替换锁定脚本变量 + 注入 lockedStepScript --- */
                if (routeType == RouteType.AIWithLockedRoute && lockedStepNos?.Count > 0)
                {
                    var lockVarReplaceService = new LockVariableReplacementService(
                        new LockTestCaseQueryBLL(),
                        new TestCaseVariableService(),
                        BuiltinVariableManager.Instance);
                    await lockVarReplaceService.ReplaceVariablesInLockScriptsAsync(
                        testCaseId, suiteId, runGuid);

                    result = await PopulateLockedStepScriptsAsync(result, testCaseId, suiteId, runGuid);
                }

                await executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "ReplaceVariables", "Success",
                    startTime: replaceStart, endTime: DateTime.Now,
                    outputSnapshot: JsonConvert.SerializeObject(new
                    {
                        routeType = routeType.ToString(),
                        resolvedCount = variables.Count
                    }));

                return result;
            }
            catch (InvalidOperationException)
            {
                throw; // 校验失败，向上抛出
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[PhaseExecutor] Variable replacement failed: TestCaseId={testCaseId}, {ex.Message}");
                await executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "ReplaceVariables", "Failed",
                    startTime: replaceStart, endTime: DateTime.Now,
                    errorMessage: ex.Message);

                /* 写入 Phase 级别 DebugInfo */
                await WritePhaseDebugInfoAsync(runGuid, suiteId, testCaseId,
                    "ReplaceVariables", ex);

                /* Variable replacement failure does not block execution, return original testStepComplete */
                return testStepComplete;
            }
        }

        /// <summary>
        /// 将锁定步骤的脚本注入到 testStepComplete 的 steps JSON 中
        /// 匹配 step_no，将 LockTestCaseQuery 中的 TestScript 写入 lockedStepScript 字段
        /// </summary>
        private async Task<string> PopulateLockedStepScriptsAsync(
            string testStepComplete, long testCaseId, long suiteId, string runGuid = "")
        {
            try
            {
                var lockStatusProvider = new LockStatusProvider(
                    new TestCaseBLL(), new TestCaseRunResultBLL());
                var lockResult = await lockStatusProvider.GetLockedStepsAsync(testCaseId, suiteId);
                if (lockResult.Data == null || !lockResult.Data.Any())
                {
                    LogHelper.Warn(
                        $"[PopulateLockedStepScripts] No locked steps found: TestCaseId={testCaseId}");
                    return testStepComplete;
                }

                /* 收集所有锁定步骤的脚本和 MCP 工具调用信息，key=stepNo */
                var lockedStepScripts = new Dictionary<int, (string script, string lockTestSteps)>();
                var lockedMcpToolCalls = new Dictionary<int, (string toolName, int useTool, string toolInput, string lockTestSteps)>();

                foreach (var lockEntity in lockResult.Data
                    .Where(l => l.IsStepLock))
                {
                    var script = lockEntity.TestScript;
                    bool testScriptEmpty = string.IsNullOrEmpty(script);
                    bool genPhaseEmpty = string.IsNullOrEmpty(lockEntity.GenPhase_TestScript);

                    if (testScriptEmpty)
                    {
                        script = lockEntity.GenPhase_TestScript;
                        if (!genPhaseEmpty)
                        {
                            LogHelper.Warn(
                                $"[PopulateLockedStepScripts] StepNo={lockEntity.StepNo}: TestScript is empty, " +
                                $"falling back to GenPhase_TestScript");
                        }
                    }

                    if (string.IsNullOrEmpty(script))
                    {
                        LogHelper.Warn(
                            $"[PopulateLockedStepScripts] StepNo={lockEntity.StepNo}: " +
                            $"both TestScript and GenPhase_TestScript are empty, skipping. " +
                            $"TestSteps={lockEntity.TestSteps}");
                        continue;
                    }

                    if (!SecurityHelper.IsBase64String(script))
                    {
                        script = SecurityHelper.Base64Encoded(script);
                    }
                    lockedStepScripts[lockEntity.StepNo] = (script, lockEntity.TestSteps ?? "");

                    /* 同时收集 MCP 工具调用信息 (对应 Dify YAML 中的 MCPToolCallName/UseMcpToolCall/MCPToolCallInput) */
                    if (lockEntity.UseMCPToolCall == 1 && !string.IsNullOrEmpty(lockEntity.MCPToolCallName))
                    {
                        lockedMcpToolCalls[lockEntity.StepNo] = (
                            lockEntity.MCPToolCallName,
                            lockEntity.UseMCPToolCall,
                            lockEntity.MCPToolCallInput ?? "",
                            lockEntity.TestSteps ?? ""
                        );
                    }
                }

                if (!lockedStepScripts.Any()) return testStepComplete;

                /* 解析 JSON，注入 lockedStepScript 字段 */
                bool isBase64 = SecurityHelper.IsBase64String(testStepComplete);
                string json = isBase64
                    ? SecurityHelper.Base64Decoded(testStepComplete)
                    : testStepComplete;

                var stepObj = JObject.Parse(json);
                var steps = stepObj["steps"] as JArray;
                if (steps == null) return testStepComplete;

                int populatedCount = 0;
                int skippedMisalignedCount = 0;
                foreach (var step in steps)
                {
                    int stepNo = step["step_no"]?.Value<int>() ?? 0;
                    if (stepNo > 0 && lockedStepScripts.TryGetValue(stepNo, out var lockedEntry))
                    {
                        string stepAction = step["action"]?.Value<string>() ?? "";

                        /* Composite-key validation: stepNo + action content.
                         * Defense against stepNo shift when case is edited (insert/delete auxiliary steps):
                         *   If user adds/removes a step, all subsequent stepNo shift, but Lock table still
                         *   has old stepNo → old records would be injected into wrong steps.
                         *   Validate that lock.TestSteps action part matches current step.action.
                         *   If mismatch → skip injection entirely (lockedStepScript + mcpToolCallInput),
                         *   let normal LLM generation handle it, AutoLock will write correct record next run. */
                        string lockAction = StripStepNoPrefix(lockedEntry.lockTestSteps);
                        if (!IsActionMatch(lockAction, stepAction))
                        {
                            skippedMisalignedCount++;
                            LogHelper.Warn(
                                $"[PopulateLockedStepScripts] StepNo={stepNo}: ACTION MISMATCH — " +
                                $"lock.TestSteps='{lockedEntry.lockTestSteps}' but step.action='{stepAction}'. " +
                                $"Case likely edited (step inserted/deleted). Skipping injection to prevent misalignment.");
                            continue;
                        }

                        /* P-Fix-HostPlaceholder-V3: Restore {{host}} placeholder in locked scripts.
                         * ScriptHelper.ReplaceHost (AutoLock save) replaces real hostname with
                         * {{host}} placeholder for environment portability. Dify workflow path
                         * restores it via Python (testscript.replace("{{host}}", parsed.hostname)).
                         * Standard Run path previously had NO restoration → http://{{host}}:5173/prd
                         * → ERR_NAME_NOT_RESOLVED. Fix: extract host from step.action URLs and
                         * replace {{host}} before injecting. Affects ALL projects with locked scripts.
                         *
                         * V3 FIX (2026-07-27): Previous check `scriptToInject.Contains("{{host}}")`
                         * was on the BASE64 string — but Base64 encoding transforms the bytes, so
                         * literal "{{host}}" NEVER appears in the Base64 representation. The check
                         * was always false → restoration never executed → ERR_NAME_NOT_RESOLVED.
                         * Correct flow: decode → check decoded → replace → re-encode.
                         * Evidence: runGuid=ea1a4d3a Step1 RunpassPage — Base64 didn't contain
                         * "{{host}}" but decoded script did (value: "http://{{host}}:5173/runpass"). */
                        string scriptToInject = lockedEntry.script;
                        try
                        {
                            string decodedForHostCheck = SecurityHelper.Base64Decoded(scriptToInject);
                            if (decodedForHostCheck.Contains("{{host}}"))
                            {
                                /* P-Fix-HostFromLock (2026-07-30): Try 3 sources for host, in order:
                                 * 1. step.action URLs (original V3 — works when action contains URL)
                                 * 2. Other lock records' scripts (decoded — works for precondition
                                 *    steps where action has no URL but sibling lock scripts do)
                                 * 3. Fall back to warning (no host found)
                                 *
                                 * Evidence: runGuid=43c5c613 Step1 "Switch to project" — step.action
                                 * was "Switch to project 'Testing Coworker'" (no URL), precondition
                                 * step.action was "Select parent entity (ProjectList)" (no URL).
                                 * Original ExtractHostFromSteps(steps) only scanned step.action →
                                 * returned null → {{host}} not restored → ERR_NAME_NOT_RESOLVED.
                                 * Fix: also scan ALL lock records' decoded scripts for URL, since
                                 * every lock script contains `http://{{host}}:5173/...` and we can
                                 * extract "localhost" or real hostname from any sibling script. */
                                string hostToRestore = ExtractHostFromSteps(steps);
                                if (string.IsNullOrEmpty(hostToRestore))
                                {
                                    // Fallback 1: scan sibling lock records' decoded scripts for URL
                                    hostToRestore = ExtractHostFromLockRecords(lockedStepScripts);
                                }

                                if (string.IsNullOrEmpty(hostToRestore))
                                {
                                    // P-Fix-HostFallback (2026-07-30): Final fallback — {{host}}
                                    // is ONLY produced by ScriptHelper.ReplaceHost which replaces the
                                    // real hostname. In dev environment, the real hostname IS localhost.
                                    // If both ExtractHostFromSteps and ExtractHostFromLockRecords fail
                                    // (e.g., only one lock record and it also contains {{host}}), default
                                    // to "localhost" rather than leaving {{host}} unreplaced.
                                    // Evidence: runGuid=ece19144 Step1 — single lock record with
                                    // http://{{host}}:5173/login, both extractors returned null →
                                    // script injected with {{host}} → ERR_NAME_NOT_RESOLVED.
                                    hostToRestore = "localhost";
                                    LogHelper.Warn(
                                        $"[PopulateLockedStepScripts] StepNo={stepNo}: both host extractors returned null, " +
                                        $"defaulting to 'localhost' for {{{{host}}}} replacement");
                                }

                                string restoredScript = decodedForHostCheck.Replace("{{host}}", hostToRestore);
                                scriptToInject = SecurityHelper.Base64Encoded(restoredScript);
                                LogHelper.Info(
                                    $"[PopulateLockedStepScripts] StepNo={stepNo}: restored {{{{host}}}} → '{hostToRestore}'");
                            }
                        }
                        catch (Exception hostEx)
                        {
                            LogHelper.Warn(
                                $"[PopulateLockedStepScripts] StepNo={stepNo}: {{{{host}}}} replacement failed: {hostEx.Message}");
                        }
                        step["lockedStepScript"] = scriptToInject;

                        /* Inject MCP tool call info — but ONLY for non-auxiliary steps.
                         * Defense against lock-feedback misalignment loop:
                         *   Auxiliary steps (wait-for-page-loaded, login, start, end) should never
                         *   carry click/select MCPToolCallInput. If a lock record has one, it is
                         *   misaligned (carrying the next step's intent). Skip injection to prevent
                         *   the misalignment from propagating into RunResult → AutoLock → Lock table. */
                        if (lockedMcpToolCalls.TryGetValue(stepNo, out var mcpCall))
                        {
                            if (StepClassificationHelper.IsAuxiliaryStep(stepAction)
                                || StepClassificationHelper.IsAuxiliaryStep(stepNo))
                            {
                                LogHelper.Warn(
                                    $"[PopulateLockedStepScripts] StepNo={stepNo}: auxiliary step action " +
                                    $"'{stepAction}' has MCP tool call in lock record, skipping mcpToolCallInput " +
                                    $"injection (misalignment defense)");
                            }
                            else
                            {
                                step["mcpToolCallName"] = mcpCall.toolName;
                                step["useMcpToolCall"] = mcpCall.useTool;
                                step["mcpToolCallInput"] = mcpCall.toolInput;
                            }
                        }

                        populatedCount++;
                    }
                }

                if (skippedMisalignedCount > 0)
                {
                    LogHelper.Warn(
                        $"[PopulateLockedStepScripts] TestCaseId={testCaseId}: {skippedMisalignedCount} step(s) " +
                        $"skipped due to action mismatch (case edited?). These steps will use normal LLM generation.");
                }

                if (populatedCount > 0)
                {
                    string modifiedJson = stepObj.ToString(Formatting.None);
                    string result = isBase64
                        ? SecurityHelper.Base64Encoded(modifiedJson)
                        : modifiedJson;
                    LogHelper.Info(
                        $"[PopulateLockedStepScripts] Injected {populatedCount} locked scripts: TestCaseId={testCaseId}");
                    return result;
                }

                return testStepComplete;
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[PopulateLockedStepScripts] Failed: TestCaseId={testCaseId}, {ex.Message}");
                try
                {
                    await _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                    {
                        DebugInfoCollector.System(
                            ex,
                            context: "PopulateLockedStepScripts failed",
                            testCaseId: testCaseId,
                            suggestion: "Check lock step script format and step_no mapping")
                    }, runGuid);
                }
                catch { }
                return testStepComplete;
            }
        }

        /// <summary>
        /// Extract hostname from the first step.action that contains a URL.
        /// Used to restore {{host}} placeholder in locked scripts (P-Fix-HostPlaceholder).
        /// Example: "Access page url http://localhost:5173/prd" → "localhost"
        /// Returns null if no step.action contains a URL.
        /// </summary>
        private static string ExtractHostFromSteps(JArray steps)
        {
            if (steps == null) return null;
            var urlRegex = new System.Text.RegularExpressions.Regex(
                @"https?://([^:/]+)",
                System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            foreach (var step in steps)
            {
                string action = step["action"]?.Value<string>() ?? "";
                var match = urlRegex.Match(action);
                if (match.Success && match.Groups.Count > 1)
                {
                    return match.Groups[1].Value;
                }
            }
            return null;
        }

        /// <summary>
        /// P-Fix-HostFromLock (2026-07-30): Extract host from sibling lock records'
        /// decoded scripts. Used as fallback when ExtractHostFromSteps finds no URL
        /// in step.action (e.g., precondition steps like "Select parent entity").
        ///
        /// Lock scripts saved by AutoLock contain `http://{{host}}:PORT/path` (after
        /// ScriptHelper.ReplaceHost replaces real hostname with {{host}}). When we
        /// find `{{host}}` placeholder in the URL, we know the original host was
        /// "localhost" (dev environment) — return "localhost".
        ///
        /// If a lock script somehow contains a real URL (not yet ReplaceHost'd),
        /// extract the real hostname.
        ///
        /// Evidence: runGuid=43c5c613 Step1 "Switch to project" — step.action had
        /// no URL, but lock script contained `http://{{host}}:5173/home`. This
        /// method decodes the lock script, finds `{{host}}:5173`, returns
        /// "localhost" → PopulateLockedStepScripts restores {{host}} → localhost.
        /// </summary>
        private static string ExtractHostFromLockRecords(
            Dictionary<int, (string script, string lockTestSteps)> lockedStepScripts)
        {
            if (lockedStepScripts == null || !lockedStepScripts.Any()) return null;

            var urlRegex = new System.Text.RegularExpressions.Regex(
                @"https?://([^:/]+)",
                System.Text.RegularExpressions.RegexOptions.IgnoreCase);

            foreach (var kvp in lockedStepScripts)
            {
                string scriptB64 = kvp.Value.script;
                if (string.IsNullOrEmpty(scriptB64)) continue;
                try
                {
                    string decoded = SecurityHelper.Base64Decoded(scriptB64);
                    var match = urlRegex.Match(decoded);
                    if (match.Success && match.Groups.Count > 1)
                    {
                        string host = match.Groups[1].Value;
                        // {{host}} placeholder means original was "localhost" (dev env)
                        // — ScriptHelper.ReplaceHost only replaces real hostnames,
                        // so {{host}} in URL = localhost was the original.
                        if (host == "{{host}}")
                        {
                            return "localhost";
                        }
                        return host;
                    }
                }
                catch
                {
                    // Ignore decode errors — try next record
                }
            }
            return null;
        }

        /// <summary>
        /// Strip the leading "N. " step-number prefix from TestSteps text.
        /// "2. click 'New Quotation'" → "click 'New Quotation'"
        /// </summary>
        private static string StripStepNoPrefix(string testSteps)
        {
            if (string.IsNullOrEmpty(testSteps)) return "";
            var match = System.Text.RegularExpressions.Regex.Match(testSteps, @"^\d+\.\s*");
            return match.Success ? testSteps.Substring(match.Length) : testSteps;
        }

        /// <summary>
        /// Fuzzy match lock action (from TestSteps) with current step action.
        /// Handles description length differences between lock time and standardization time:
        ///   - Exact match → true
        ///   - One contains the other (case-insensitive) → true
        ///   - Otherwise → false (case likely edited, stepNo shifted)
        /// </summary>
        private static bool IsActionMatch(string lockAction, string stepAction)
        {
            if (string.IsNullOrEmpty(lockAction) && string.IsNullOrEmpty(stepAction)) return true;
            if (string.IsNullOrEmpty(lockAction) || string.IsNullOrEmpty(stepAction)) return false;

            // Exact match (case-insensitive)
            if (string.Equals(lockAction, stepAction, StringComparison.OrdinalIgnoreCase)) return true;

            // Containment match — handles "click 'New Quotation'" vs "On Dashboard, click 'New Quotation' button"
            if (lockAction.IndexOf(stepAction, StringComparison.OrdinalIgnoreCase) >= 0
                || stepAction.IndexOf(lockAction, StringComparison.OrdinalIgnoreCase) >= 0)
            {
                return true;
            }

            return false;
        }

        public async Task<string> Phase2_LoginAsync(
            string runGuid, long suiteId, long testCaseId,
            string config, int isMonitor,
            string scheme, string testCase, string certificate,
            long environmentId, int stepCount, ExecutionTraceBLL executionTraceBll,
            bool requiresLogin = true, byte debugMode = 0)
        {
            if (!requiresLogin)
            {
                LogHelper.Info(
                    $"[PhaseExecutor] runGuid={runGuid}, TestCaseId={testCaseId} does not require login, skipping");
                await executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "Phase2_Login", "Skipped",
                    startTime: DateTime.Now, endTime: DateTime.Now,
                    outputSnapshot: "no login required");
                return null;
            }

            var loginStart = DateTime.Now;
            JObject loginResult;
            try
            {
                loginResult = await _mcpService.McpLogin(runGuid, config, isMonitor, debugMode);
            }
            catch (Exception loginEx)
            {
                LogHelper.Error(
                    $"[PhaseExecutor] runGuid={runGuid}, MCP login failed: {loginEx.Message}");
                await executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "Phase2_Login", "Failed",
                    startTime: loginStart, endTime: DateTime.Now,
                    errorMessage: loginEx.Message);

                /* 写入 Phase 级别 DebugInfo，通过 runGuid 关联 */
                await WritePhaseDebugInfoAsync(runGuid, suiteId, testCaseId,
                    "Phase2_Login", loginEx);

                throw;
            }

            await executionTraceBll.WriteTraceAsync(
                runGuid, suiteId, testCaseId,
                "Phase2_Login", "Success",
                startTime: loginStart, endTime: DateTime.Now);

            await _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
            {
                DebugInfoCollector.BrowserLifecycle(
                    "Browser opened and logged in successfully",
                    $"Login completed, browserId={runGuid}",
                    testCaseId: testCaseId,
                    suggestion: "Browser session is ready for step execution")
            }, runGuid);

            string domeFileUrl = loginResult.GetValue("html")?.ToString() ?? "";
            string screenshotUrl = loginResult.GetValue("img")?.ToString() ?? "";

            await _resultService.SaveRunResult(runGuid, scheme, testCase, certificate,
                $"start: {stepCount}", "", "", "",
                domeFileUrl, screenshotUrl,
                testCaseId, environmentId, suiteId);

            return domeFileUrl;
        }

        public async Task<List<StepExecutionResult>> Phase3_ExecuteStepsAsync(
            string runGuid, List<TestStep> steps,
            string scheme, string testCase, string certificate,
            long testCaseId, long environmentId, long suiteId,
            int isMonitor, CancellationToken cancellationToken,
            ExecutionTraceBLL executionTraceBll,
            string previousFailureSummary = "",
            string previousFailurePhase = "",
            string previousFailureDetails = "",
            string previousFailedSteps = "",
            string runMode = "standard",
            long projectId = 0,
            string startUrl = null,
            string loginConfig = "",
            byte debugMode = 0,
            /* P-Appium-PlatformRoute: 0=Web/Playwright, 1=Android/Appium, 2=iOS/Appium.
               Optional default 0 keeps other callers compiling (web unchanged). */
            int testPlatform = 0,
            /* P-Role-DeviceRoute: 透传 deviceProfile（base64 JSON camelCase，§4.1）。
               Optional default null keeps other callers compiling（无配置 → 零注入）。 */
            string deviceProfileBase64 = null,
            JObject mobileCaseContext = null)
        {
            return await _stepExecutor.ExecuteAllStepsAsync(
                runGuid, steps, scheme, testCase, certificate,
                testCaseId, environmentId, suiteId, isMonitor,
                cancellationToken, executionTraceBll,
                previousFailureSummary, previousFailurePhase,
                previousFailureDetails, previousFailedSteps,
                runMode, projectId, startUrl,
                loginConfig, debugMode, testPlatform, deviceProfileBase64, mobileCaseContext);
        }

        public async Task<string> Phase4_CloseBrowserAsync(
            string runGuid, long suiteId, long testCaseId,
            int isMonitor, ExecutionTraceBLL executionTraceBll)
        {
            var closeStart = DateTime.Now;
            string videoUrl = "";
            try
            {
                var closeResult = await _mcpService.McpCloseBrowser(runGuid, isMonitor);
                if (closeResult.GetValue("status")?.ToString() == "success")
                    videoUrl = closeResult.GetValue("result")?.ToString() ?? "";

                await executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "Phase4_CloseBrowser", "Success",
                    startTime: closeStart, endTime: DateTime.Now,
                    outputSnapshot: JsonConvert.SerializeObject(new
                    {
                        hasVideoUrl = !string.IsNullOrEmpty(videoUrl),
                        videoUrlLength = videoUrl?.Length ?? 0
                    }));

                await _debugBll.SaveDebugInfoAsync(suiteId, new List<DebugInfoEntry>
                {
                    DebugInfoCollector.BrowserLifecycle(
                        "Browser closed successfully",
                        $"Browser session {runGuid} closed, videoUrl={(string.IsNullOrEmpty(videoUrl) ? "none" : videoUrl)}",
                        testCaseId: testCaseId,
                        suggestion: "Execution completed, browser resources released")
                }, runGuid);
            }
            catch (Exception closeEx)
            {
                LogHelper.Warn(
                    $"[PhaseExecutor] runGuid={runGuid}, close browser failed: {closeEx.Message}");

                await executionTraceBll.WriteTraceAsync(
                    runGuid, suiteId, testCaseId,
                    "Phase4_CloseBrowser", "Failed",
                    startTime: closeStart, endTime: DateTime.Now,
                    errorMessage: closeEx.Message);

                await WritePhaseDebugInfoAsync(runGuid, suiteId, testCaseId,
                    "Phase4_CloseBrowser", closeEx);
            }
            return videoUrl;
        }

        /// <summary>
        /// 写入 Phase 级别 DebugInfo，通过 runGuid 关联到运行记录
        /// </summary>
        private async Task WritePhaseDebugInfoAsync(
            string runGuid, long suiteId, long testCaseId,
            string phaseName, Exception exception)
        {
            try
            {
                var entries = new List<DebugInfoEntry>();

                // P1 fix: 检测基础设施崩溃 (MCP Server 不可达、连接被拒绝等)，
                // 写入 InfrastructureCrash 类型 DebugInfo (前端会置顶 Alert 显示)
                if (OrchestratorStepExecutor.IsInfrastructureCrash(exception))
                {
                    var detail = $"Phase: {phaseName}\n" +
                                 $"Exception: {exception.GetType().FullName}\n" +
                                 $"Message: {exception.Message}";
                    entries.Add(DebugInfoCollector.InfrastructureCrash(
                        crashType: "MCP_SERVER_UNREACHABLE",
                        message: $"[{phaseName}] {exception.Message}",
                        detail: detail,
                        testCaseId: testCaseId,
                        runGuid: runGuid,
                        suggestion: "MCP Server (port 8002) is unreachable. " +
                                    "Check if the Python process is running. " +
                                    "Restart MCP Server if needed: cd CN_Digital_AITesting_MCPPlaywrightCMP && python main.py"));
                    LogHelper.Error(
                        $"[PhaseExecutor] Infrastructure crash detected: runGuid={runGuid}, phase={phaseName}, error={exception.Message}");
                }

                entries.Add(DebugInfoCollector.System(
                    exception,
                    context: $"{phaseName} phase failed",
                    testCaseId: testCaseId,
                    suggestion: $"Check {phaseName} logs and configuration for root cause"));

                await _debugBll.SaveDebugInfoAsync(suiteId, entries, runGuid);
            }
            catch (Exception debugEx)
            {
                LogHelper.Warn($"[PhaseExecutor] DebugInfo write failed: {debugEx.Message}");
            }
        }
    }
}