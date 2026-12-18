using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Phase 2 of the step-execution pipeline refactor (Wave 3 Task 9).
    ///
    /// Owns the Interactive Case Recorder (v3.0) integration: pause-triggered
    /// recording, failure-triggered recording, the B5 fix that marks
    /// RunStatus = Recording before SaveRunResult, and the Plan-B sediment
    /// of recorded steps into CapabilityLearned.
    ///
    /// Extracted from OrchestratorStepExecutor.cs (7086 lines) to reduce the
    /// main executor's surface area. Behavior is preserved verbatim — only
    /// the location of the code has changed.
    ///
    /// Three entry points (all routed through <see cref="ProcessAsync"/>):
    ///   - <see cref="StepPhaseKind.PauseCheck"/>           → step-boundary pause check
    ///   - <see cref="StepPhaseKind.FailureRecording"/>     → post-failure recording trigger
    ///   - <see cref="StepPhaseKind.MarkRecordingBeforeSave"/> → B5 fix before SaveRunResult
    ///
    /// Spec: arch-debt-paydown-from-phase4-audit Wave 3 Task 9 Phase 2.
    /// Original code: OrchestratorStepExecutor.cs L107-118, L1648-1687, L2162-2196,
    ///   L2253-2270, L2278-2435, L2441-2525, L2530-2554, L2562-2650, L5131-5147, L6057-6076.
    /// </summary>
    internal sealed class RecordingCoordinatorPhase : IStepPhaseHandler
    {
        public string PhaseName => "RecordingCoordinator";

        /* ── Recording infrastructure (injected via SetRecordingInfrastructure) ── */
        private bool _enableRecording = false;
        private bool _isRecordingCompleted = false;
        private RecordingWaiter _recordingWaiter;
        private RecordingCoordinator _recordingCoordinator;

        /* ── External dependencies (injected once via constructor) ── */
        private readonly OrchestratorMcpService _mcpService;
        private readonly OrchestratorResultService _resultService;
        private readonly CapabilityLearnedBLL _capabilityLearnedBll;
        private readonly Func<long, string> _resolveProjectKey;
        private long _projectId = 0;

        /// <summary>
        /// Construct the phase. The <paramref name="resolveProjectKey"/> delegate
        /// is the executor's ResolveProjectKey method (kept there because it is
        /// also used by Gap / FastPath / AutoHeal paths that remain in the executor).
        /// </summary>
        public RecordingCoordinatorPhase(
            OrchestratorMcpService mcpService,
            OrchestratorResultService resultService,
            CapabilityLearnedBLL capabilityLearnedBll,
            Func<long, string> resolveProjectKey)
        {
            _mcpService = mcpService;
            _resultService = resultService;
            _capabilityLearnedBll = capabilityLearnedBll;
            _resolveProjectKey = resolveProjectKey;
        }

        /// <summary>
        /// Inject recording infrastructure and enable/disable recording mode.
        /// Called by CaseExecutionOrchestrator in "Run with Recording" mode.
        /// null arguments disable recording (backwards compatible).
        ///
        /// Moved from OrchestratorStepExecutor.SetRecordingInfrastructure.
        /// </summary>
        public void SetRecordingInfrastructure(
            RecordingWaiter waiter,
            RecordingCoordinator coordinator,
            bool enableRecording = true)
        {
            _recordingWaiter = waiter;
            _recordingCoordinator = coordinator;
            _enableRecording = enableRecording && waiter != null && coordinator != null;
            LogHelper.Info(
                $"[StepExecutor-Recording] SetRecordingInfrastructure called: " +
                $"enableRecording={enableRecording}, waiterNull={waiter == null}, " +
                $"coordinatorNull={coordinator == null}, finalEnable={_enableRecording}");
        }

        /// <summary>
        /// Set the projectId for the current case. Called by the executor at
        /// the start of ExecuteAllStepsAsync. Used by Plan-B sediment
        /// (UpsertRecordedStepsToCapabilityLearnedAsync).
        /// </summary>
        public void SetProjectId(long projectId)
        {
            _projectId = projectId;
        }

        /// <summary>True when recording mode is enabled for the current case.</summary>
        public bool IsEnabled => _enableRecording;

        /// <summary>
        /// Per-case guard: once recording completes, do not enter recording again
        /// for the same case. Mirrors the original _isRecordingCompleted field.
        /// </summary>
        public bool IsRecordingCompleted
        {
            get => _isRecordingCompleted;
            set => _isRecordingCompleted = value;
        }

        /// <summary>
        /// Unified entry point required by <see cref="IStepPhaseHandler"/>.
        /// Dispatches to the sub-phase handler indicated by
        /// <see cref="StepPhaseContext.PhaseKind"/>. See the class doc for the
        /// three supported kinds.
        ///
        /// ShortCircuit + Data=RecordingDecision means the recording phase took
        /// action and the caller must inspect the decision (insert recorded steps
        /// and break, or mark remaining steps as skipped and break).
        /// Continue means the phase did not take action and the caller should
        /// proceed with the normal flow.
        /// </summary>
        public async Task<PhaseResult> ProcessAsync(StepPhaseContext context)
        {
            if (context == null || string.IsNullOrEmpty(context.RunGuid))
            {
                return new PhaseResult(PhaseOutcome.Continue, "null context");
            }

            switch (context.PhaseKind)
            {
                case StepPhaseKind.PauseCheck:
                    return await HandlePauseCheckAsync(context);

                case StepPhaseKind.FailureRecording:
                    return await HandleFailureRecordingAsync(context);

                case StepPhaseKind.MarkRecordingBeforeSave:
                    return await HandleMarkRecordingBeforeSaveAsync(context);

                default:
                    return new PhaseResult(PhaseOutcome.Continue,
                        $"unknown PhaseKind={context.PhaseKind}");
            }
        }

        // ────────────────────────────────────────────────────────────────────
        //  Sub-phase: PauseCheck
        // ────────────────────────────────────────────────────────────────────

        /// <summary>
        /// Step-boundary pause check. If the user requested a pause and recording
        /// is enabled, clear the pause flag and enter Recording state.
        ///
        /// Moved from OrchestratorStepExecutor.cs L1648-1687.
        /// </summary>
        private async Task<PhaseResult> HandlePauseCheckAsync(StepPhaseContext context)
        {
            if (!_enableRecording || _recordingWaiter == null
                || !_recordingWaiter.IsPauseRequested(context.RunGuid))
            {
                return new PhaseResult(PhaseOutcome.Continue, "no pause requested");
            }

            _recordingWaiter.ClearPauseRequest(context.RunGuid);

            var pauseCompleted = await EnterRecordingAndWaitAsync(
                context.RunGuid, context.StepNo, "User paused", "Pause",
                context.CancellationToken);

            var decision = new RecordingDecision { Handled = true, Completed = pauseCompleted };
            if (pauseCompleted)
            {
                var recordedSteps = await _recordingCoordinator.GetRecordedStepsAsync(context.RunGuid);
                decision.RecordedSteps = ConvertToTestSteps(recordedSteps);
                LogHelper.Info(
                    $"[StepExecutor-Recording] runGuid={context.RunGuid}, pause recording completed: " +
                    $"inserted {decision.RecordedSteps.Count} steps after Step{context.StepNo}");
            }
            else
            {
                LogHelper.Warn(
                    $"[StepExecutor-Recording] runGuid={context.RunGuid}, pause recording timed out, aborting");
                decision.TimeoutReason = $"Recording timed out (user pause, 30min)";
            }
            return new PhaseResult(PhaseOutcome.ShortCircuit,
                pauseCompleted ? "pause recording completed" : "pause recording timed out",
                decision);
        }

        // ────────────────────────────────────────────────────────────────────
        //  Sub-phase: FailureRecording
        // ────────────────────────────────────────────────────────────────────

        /// <summary>
        /// Post-failure recording trigger. If recording is enabled and not yet
        /// completed for this case, enter Recording state. Recording takes
        /// priority over pause when both are set (pause flag is cleared).
        ///
        /// Moved from OrchestratorStepExecutor.cs L2162-2196.
        /// </summary>
        private async Task<PhaseResult> HandleFailureRecordingAsync(StepPhaseContext context)
        {
            LogHelper.Info(
                $"[StepExecutor-Recording] runGuid={context.RunGuid}, Step{context.StepNo} failed, " +
                $"recording check: enable={_enableRecording}, " +
                $"waiterNull={_recordingWaiter == null}, completed={_isRecordingCompleted}");

            if (!_enableRecording || _recordingWaiter == null || _isRecordingCompleted)
            {
                return new PhaseResult(PhaseOutcome.Continue, "recording not eligible");
            }

            _recordingWaiter.ClearPauseRequest(context.RunGuid);

            var failCompleted = await EnterRecordingAndWaitAsync(
                context.RunGuid, context.StepNo, context.FailureReason, "Failure",
                context.CancellationToken);

            var decision = new RecordingDecision { Handled = true, Completed = failCompleted };
            if (failCompleted)
            {
                var recordedSteps = await _recordingCoordinator.GetRecordedStepsAsync(context.RunGuid);
                decision.RecordedSteps = ConvertToTestSteps(recordedSteps);
                _isRecordingCompleted = true;
                LogHelper.Info(
                    $"[StepExecutor-Recording] runGuid={context.RunGuid}, failure recording completed: " +
                    $"inserted {decision.RecordedSteps.Count} steps after failed Step{context.StepNo}");
                // Task 5 (改动 4): Do NOT auto-continue to execute the next step. Recorded steps
                // are persisted to TestStepComplete by the frontend; the user reviews screenshots,
                // edits intent nouns, then clicks Run From Start to re-enter the step loop.
                return new PhaseResult(PhaseOutcome.ShortCircuit,
                    "failure recording completed", decision);
            }

            // Timeout → fall through to existing fail logic (caller marks remaining steps skipped).
            LogHelper.Warn(
                $"[StepExecutor-Recording] runGuid={context.RunGuid}, failure recording timed out, aborting");
            return new PhaseResult(PhaseOutcome.Continue, "failure recording timed out", decision);
        }

        // ────────────────────────────────────────────────────────────────────
        //  Sub-phase: MarkRecordingBeforeSave (B5 fix)
        // ────────────────────────────────────────────────────────────────────

        /// <summary>
        /// B5 fix: when recording is enabled and a step just failed, mark
        /// RunStatus = Recording BEFORE SaveRunResult is called. Otherwise
        /// SaveRunResult's internal Task.Run(TryCloseLoopAsync) would mark the
        /// case as Finished before the recording check fires, making the
        /// recording panel disappear from the frontend.
        ///
        /// Moved from OrchestratorStepExecutor.cs L5131-5147 and L6057-6076.
        /// </summary>
        private async Task<PhaseResult> HandleMarkRecordingBeforeSaveAsync(StepPhaseContext context)
        {
            if (!_enableRecording)
            {
                return new PhaseResult(PhaseOutcome.Continue, "recording disabled");
            }

            try
            {
                await _resultService.MarkRecordingStatusAsync(context.RunGuid);
            }
            catch (Exception ex)
            {
                // P-Fix-CatchMarkRecording: log label distinguishes main-exec vs catch branch.
                string label = string.IsNullOrEmpty(context.StepLabel) ? "Step" + context.StepNo : context.StepLabel;
                LogHelper.Warn(
                    $"[StepExecutor-Recording] runGuid={context.RunGuid}, {label}: " +
                    $"MarkRecordingStatusAsync failed: {ex.Message}");
            }
            return new PhaseResult(PhaseOutcome.Continue, "mark-recording attempted");
        }

        // ────────────────────────────────────────────────────────────────────
        //  Core: EnterRecordingAndWaitAsync
        // ────────────────────────────────────────────────────────────────────

        /// <summary>
        /// Enter Recording state and block waiting for the frontend "Complete
        /// Recording" signal (failure-trigger + pause-trigger unified entry).
        /// 1. Notify RecordingCoordinator with trigger info (stepNo / reason / triggerType)
        /// 2. Call WaitAsync to block (30 min timeout, see spec §8 Performance Targets)
        ///
        /// Moved verbatim from OrchestratorStepExecutor.cs L2278-2435.
        /// </summary>
        /// <returns>true=recording completed; false=timeout/cancel</returns>
        private async Task<bool> EnterRecordingAndWaitAsync(
            string runGuid, int stepNo, string reason, string triggerType,
            CancellationToken cancellationToken)
        {
            if (_recordingCoordinator == null || _recordingWaiter == null)
            {
                return false;
            }

            // Force Stop cancels the wait
            if (cancellationToken.IsCancellationRequested)
            {
                return false;
            }

            await _recordingCoordinator.NotifyCasePausedAsync(runGuid, stepNo, reason, triggerType);

            LogHelper.Info(
                $"[StepExecutor-Recording] runGuid={runGuid}, Step{stepNo} entering Recording " +
                $"(trigger={triggerType}, reason={reason}), waiting for user to complete...");

            // 30 min timeout (spec §8). cancellationToken wakes on Force Stop.
            var recordingTimeout = TimeSpan.FromMinutes(30);
            var waitTask = _recordingWaiter.WaitAsync(runGuid, recordingTimeout);

            // Background task: poll RecordingInProgress status → call MCP start_recording
            // to inject JS listeners. After the user clicks "Start Recording" the
            // RecordingCoordinator.Status flips to RecordingInProgress.
            var mcpStartCts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            var mcpStartTask = Task.Run(async () =>
            {
                try
                {
                    while (!waitTask.IsCompleted && !mcpStartCts.Token.IsCancellationRequested)
                    {
                        var status = await _recordingCoordinator.GetStatusAsync(runGuid);
                        if (status.Status == RecordingStatus.RecordingInProgress)
                        {
                            LogHelper.Info(
                                $"[StepExecutor-Recording] runGuid={runGuid} detected RecordingInProgress, " +
                                $"calling MCP start_recording to inject JS listeners...");
                            var startResp = await _mcpService.McpStartRecording(runGuid);
                            LogHelper.Info(
                                $"[StepExecutor-Recording] runGuid={runGuid} MCP start_recording result: {startResp}");
                            return;
                        }
                        await Task.Delay(1000, mcpStartCts.Token);
                    }
                }
                catch (OperationCanceledException)
                {
                    // Normal cancellation, ignore
                }
                catch (Exception ex)
                {
                    LogHelper.Error(
                        $"[StepExecutor-Recording] runGuid={runGuid} MCP start_recording background task failed: {ex.Message}");
                }
            }, mcpStartCts.Token);

            // Wake the wait on cancellationToken (Force Stop)
            bool result = false;
            try
            {
                if (cancellationToken.CanBeCanceled)
                {
                    var tcs = new TaskCompletionSource<bool>();
                    cancellationToken.Register(() => tcs.TrySetResult(false));
                    var completed = await Task.WhenAny(waitTask, tcs.Task);
                    if (completed == tcs.Task)
                    {
                        _recordingWaiter.Cancel(runGuid);
                        result = false;
                    }
                    else
                    {
                        result = await waitTask;
                    }
                }
                else
                {
                    result = await waitTask;
                }

                // Stop the background polling task
                mcpStartCts.Cancel();

                // WaitAsync returned true (user clicked Complete) → call MCP stop_recording
                // to collect recorded actions + LLM-convert them to natural language.
                if (result)
                {
                    try
                    {
                        LogHelper.Info(
                            $"[StepExecutor-Recording] runGuid={runGuid} recording completed, " +
                            $"calling MCP stop_recording to collect actions + LLM convert...");

                        var stopResponse = await _mcpService.McpStopRecording(runGuid);
                        var recordedSteps = ParseRecordedStepsFromMcpResponse(stopResponse);

                        if (recordedSteps.Count > 0)
                        {
                            // C2-Fix: save screenshots from the MCP stop_recording response and
                            // bind ScreenshotUrl onto each matching RecordedStepItem. Previously the
                            // screenshots array in the MCP response was silently discarded because
                            // ParseRecordedStepsFromMcpResponse only parsed "actions".
                            // Spec: recording-human-in-the-loop/spec.md §2.1 改动 2.
                            RecordingScreenshotStorage.SaveScreenshotsFromMcpResponse(
                                runGuid, stopResponse, recordedSteps);

                            _recordingCoordinator.SetRecordedSteps(runGuid, recordedSteps);
                            LogHelper.Info(
                                $"[StepExecutor-Recording] runGuid={runGuid} SetRecordedSteps: {recordedSteps.Count} steps " +
                                $"(screenshots bound: {recordedSteps.Count(s => !string.IsNullOrEmpty(s.ScreenshotUrl))})");

                            // Plan-B: Sediment each recorded step to CapabilityLearned so
                            // FastPath can hit on the next run (Source="recorded",
                            // Confidence=0.5). The recorded IntentHint contains
                            // recorded_locator + container_anchor which are the recorder's
                            // ground-truth selector data — far more reliable than LLM-generated
                            // selectors. FastPath will use these directly on the next run.
                            await UpsertRecordedStepsToCapabilityLearnedAsync(runGuid, recordedSteps);
                        }
                        else
                        {
                            LogHelper.Warn(
                                $"[StepExecutor-Recording] runGuid={runGuid} stop_recording returned 0 steps " +
                                $"(response: {stopResponse})");
                        }
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Error(
                            $"[StepExecutor-Recording] runGuid={runGuid} MCP stop_recording failed: {ex.Message}");
                    }
                }
            }
            finally
            {
                // Ensure mcpStartCts is cancelled even if an exception was thrown above
                try { mcpStartCts.Cancel(); } catch { }

                /* REQ-F4: Reset RunStatus from Recording back to Running after recording ends.
                 * Covers ALL exit paths: normal completion (result=true), 30min timeout (result=false),
                 * and Force Stop (cancellationToken). Without this, ClosedLoopService B5 fix
                 * (RunStatus == Recording → return early) would skip AutoLock.
                 * Spec: three-run-isolation/spec.md REQ-F4 */
                try
                {
                    await _resultService.ResetRecordingStatusAsync(runGuid);
                }
                catch (Exception ex)
                {
                    LogHelper.Error(
                        $"[StepExecutor-Recording] runGuid={runGuid} ResetRecordingStatusAsync failed: {ex.Message}");
                }
            }

            return result;
        }

        // ────────────────────────────────────────────────────────────────────
        //  Helper: ParseRecordedStepsFromMcpResponse
        // ────────────────────────────────────────────────────────────────────

        /// <summary>
        /// Parse the RecordedStepItem list from an MCP stop_recording response.
        /// MCP JSON-RPC response format:
        ///   {"result":{"content":[{"type":"text","text":"{\"status\":\"success\",\"actions\":[...]}"}]}}
        ///
        /// Moved verbatim from OrchestratorStepExecutor.cs L2441-2525.
        /// </summary>
        private static List<RecordedStepItem> ParseRecordedStepsFromMcpResponse(JObject response)
        {
            var result = new List<RecordedStepItem>();
            if (response == null) return result;

            try
            {
                // Extract content[0].text (MCP protocol envelope)
                string jsonText = null;
                var content = response["result"]?["content"] as JArray;
                if (content != null && content.Count > 0)
                {
                    jsonText = content[0]?["text"]?.ToString();
                }

                // If no content envelope, try parsing response itself
                if (string.IsNullOrEmpty(jsonText))
                {
                    jsonText = response.ToString();
                }

                var parsed = JObject.Parse(jsonText);
                var actions = parsed["actions"] as JArray;
                if (actions == null) return result;

                foreach (var action in actions)
                {
                    // intent_hint is a JSON object from MCP's NL converter (Phase 2+).
                    // Serialize to compact JSON string so it matches TestStep.IntentHint format
                    // and can be consumed by IntentHintParser / FastPath / LLM routing.
                    // P-Fix-JsonString: MCP may serialize intent_hint as a JSON STRING (not
                    // object) to survive ASP.NET Core deserialization (string → string).
                    // Handle both: JObject → ToString(None), JValue string → Value<string>.
                    var intentHintToken = action["intent_hint"];
                    var intentHintJson = intentHintToken != null && intentHintToken.Type != JTokenType.Null
                        ? (intentHintToken.Type == JTokenType.String ? intentHintToken.Value<string>() ?? "" : intentHintToken.ToString(Formatting.None))
                        : "";

                    // P-Fix-RecordIntentHint: MCP nl_converter also writes a duplicate
                    // "record_intenthint" (snake_case) field with the SAME JSON payload,
                    // flagged as recorder-captured so the standardize pass must NOT overwrite
                    // it. This field is the authoritative source for recorded_locator +
                    // container_anchor on re-runs. FastPath prefers RecordIntentHint over
                    // IntentHint when merging cached IntentHintJson.
                    var recordIntentHintToken = action["record_intenthint"];
                    var recordIntentHintJson = recordIntentHintToken != null && recordIntentHintToken.Type != JTokenType.Null
                        ? (recordIntentHintToken.Type == JTokenType.String ? recordIntentHintToken.Value<string>() ?? "" : recordIntentHintToken.ToString(Formatting.None))
                        : "";

                    result.Add(new RecordedStepItem
                    {
                        StepNo = action["step_no"]?.Value<int>() ?? 0,
                        Action = action["action"]?.ToString() ?? "",
                        Expectation = action["expectation"]?.ToString() ?? "",
                        Parameter = action["parameter"]?.ToString() ?? "",
                        // P-Fix-PreExecProbe: carry verify_warning from MCP step_verifier
                        VerifyWarning = action["verify_warning"]?.ToString() ?? "",
                        // Carry intent_hint (incl. recorded_locator + container_anchor) to TestStep
                        IntentHint = intentHintJson,
                        // Carry immutable record_intenthint so FastPath merge can inject
                        // recorded_locator + container_anchor into cached IntentHintJson.
                        RecordIntentHint = recordIntentHintJson
                    });
                }

                var warningCount = result.Count(s => !string.IsNullOrEmpty(s.VerifyWarning));
                if (warningCount > 0)
                {
                    LogHelper.Warn(
                        $"[StepExecutor-Recording] ParseRecordedStepsFromMcpResponse: {warningCount}/{result.Count} steps " +
                        $"have probe verification warnings (element not found on current page)");
                }

                LogHelper.Info(
                    $"[StepExecutor-Recording] ParseRecordedStepsFromMcpResponse: parsed {result.Count} steps");
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[StepExecutor-Recording] ParseRecordedStepsFromMcpResponse failed: {ex.Message}, " +
                    $"response: {response}");
            }

            return result;
        }

        // ────────────────────────────────────────────────────────────────────
        //  Helper: ConvertToTestSteps
        // ────────────────────────────────────────────────────────────────────

        /// <summary>
        /// Convert RecordedStepItem DTOs to internal TestStep (recorded steps mix
        /// with handwritten steps, no marker).
        ///
        /// Moved verbatim from OrchestratorStepExecutor.cs L2530-2554.
        /// </summary>
        private static List<TestStep> ConvertToTestSteps(List<RecordedStepItem> items)
        {
            var result = new List<TestStep>();
            if (items == null) return result;

            foreach (var item in items)
            {
                result.Add(new TestStep
                {
                    StepNo = item.StepNo,
                    Action = item.Action ?? "",
                    Expectation = item.Expectation ?? "",
                    // Preserve intent_hint (incl. recorded_locator + container_anchor) so
                    // FastPath / LLM routing can use the recorded locator for this step.
                    IntentHint = item.IntentHint ?? "",
                    // P-Fix-RecordIntentHint: also copy the immutable record_intenthint so
                    // FastPath merge (OrchestratorStepExecutor L2154) can inject
                    // recorded_locator + container_anchor into cached IntentHintJson.
                    // Without this, step.RecordIntentHint is always "" → recorded locator
                    // is lost → FastPath falls back to cached capability selectors.
                    RecordIntentHint = item.RecordIntentHint ?? ""
                });
            }
            return result;
        }

        // ────────────────────────────────────────────────────────────────────
        //  Helper: UpsertRecordedStepsToCapabilityLearnedAsync (Plan-B sediment)
        // ────────────────────────────────────────────────────────────────────

        /// <summary>
        /// Plan-B: Sediment recorded steps to CapabilityLearned table.
        /// Each recorded step's IntentHint (with recorded_locator + container_anchor)
        /// is upserted as Source="recorded", Confidence=0.5. On the next run,
        /// FastPath will hit these records directly, bypassing LLM routing entirely.
        ///
        /// Moved verbatim from OrchestratorStepExecutor.cs L2562-2650.
        /// </summary>
        private async Task UpsertRecordedStepsToCapabilityLearnedAsync(
            string runGuid, List<RecordedStepItem> recordedSteps)
        {
            if (recordedSteps == null || recordedSteps.Count == 0) return;
            if (_projectId <= 0)
            {
                LogHelper.Warn(
                    $"[StepExecutor-Recording] runGuid={runGuid} Plan-B skip upsert: " +
                    $"projectId<=0 (not set)");
                return;
            }

            string projectKey = _resolveProjectKey != null ? _resolveProjectKey(_projectId) : "unknown";
            if (string.IsNullOrEmpty(projectKey) || projectKey == "unknown")
            {
                LogHelper.Warn(
                    $"[StepExecutor-Recording] runGuid={runGuid} Plan-B skip upsert: " +
                    $"projectKey='{projectKey}' (projectId={_projectId})");
                return;
            }

            int upserted = 0;
            int skipped = 0;
            foreach (var item in recordedSteps)
            {
                try
                {
                    /* Prefer record_intenthint (immutable recorder output with
                     * recorded_locator + container_anchor). Fall back to intent_hint
                     * if record_intenthint is empty. */
                    string hintJson = !string.IsNullOrEmpty(item.RecordIntentHint)
                        ? item.RecordIntentHint
                        : item.IntentHint;
                    if (string.IsNullOrEmpty(hintJson))
                    {
                        skipped++;
                        continue;
                    }

                    var hint = IntentHintParser.Parse(hintJson);
                    if (hint == null || string.IsNullOrEmpty(hint.Action))
                    {
                        skipped++;
                        continue;
                    }

                    string context = !string.IsNullOrEmpty(hint.Context) ? hint.Context : "page";
                    string action = hint.Action;
                    string targetType = !string.IsNullOrEmpty(hint.TargetType) ? hint.TargetType : "element";

                    var entity = new CapabilityLearnedEntity
                    {
                        Project = projectKey,
                        Context = context,
                        Action = action,
                        TargetType = targetType,
                        IntentHintJson = hintJson,
                        Confidence = 0.5m,
                        Source = "recorded",
                        HitCount = 0,
                        OccurrenceCount = 1,
                        LastUsedAt = DateTime.Now
                    };

                    var upsertResult = await _capabilityLearnedBll.UpsertAsync(entity);
                    if (upsertResult.Tag == 1)
                    {
                        upserted++;
                    }
                    else
                    {
                        LogHelper.Warn(
                            $"[StepExecutor-Recording] runGuid={runGuid} Plan-B upsert failed " +
                            $"for step {item.StepNo}: {upsertResult.Message}");
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[StepExecutor-Recording] runGuid={runGuid} Plan-B upsert exception " +
                        $"for step {item.StepNo}: {ex.Message}");
                }
            }

            LogHelper.Info(
                $"[StepExecutor-Recording] runGuid={runGuid} Plan-B sediment: " +
                $"upserted={upserted}, skipped={skipped}, total={recordedSteps.Count} " +
                $"(project={projectKey}, Source=recorded, Confidence=0.5)");
        }
    }

    /// <summary>
    /// Outcome of a recording sub-phase (PauseCheck or FailureRecording).
    /// Carried in <see cref="PhaseResult.Data"/> when the recording phase
    /// short-circuits the step loop.
    /// </summary>
    internal sealed class RecordingDecision
    {
        /// <summary>
        /// True if the recording phase took action (pause was requested, or
        /// failure-recording was eligible). False means the phase did nothing
        /// and the caller should proceed normally.
        /// </summary>
        public bool Handled { get; set; }

        /// <summary>True if recording completed successfully (user clicked Complete).</summary>
        public bool Completed { get; set; }

        /// <summary>
        /// Recorded steps converted to internal TestStep, ready to InsertRange
        /// into the executor's steps list. Populated only when
        /// <see cref="Completed"/> is true.
        /// </summary>
        public List<TestStep> RecordedSteps { get; set; } = new List<TestStep>();

        /// <summary>
        /// Non-empty when recording timed out. The caller uses this string as
        /// the failure reason when marking the current step as failed and
        /// downstream steps as skipped.
        /// </summary>
        public string TimeoutReason { get; set; } = "";
    }
}
