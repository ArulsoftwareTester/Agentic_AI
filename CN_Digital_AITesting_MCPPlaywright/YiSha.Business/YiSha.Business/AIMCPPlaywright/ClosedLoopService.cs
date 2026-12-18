using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 闭环检测服务 — 每步执行后检测是否该结束用例
    /// 统一 Controller (Dify 回调) 和 Orchestrator 的闭环逻辑
    ///
    /// Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine.
    /// ClosedLoopService no longer directly modifies RunStatus / CurrentRunning / calls
    /// AutoLock. Instead, it sets a signal (_endRunSignal) that the Orchestrator's
    /// EndRunAsync consumes to perform the atomic state transition + session release.
    /// This guarantees RunStatus transitions and session release always happen in the
    /// same atomic method (EndRunAsync / AbortRunAsync).
    /// </summary>
    public class ClosedLoopService
    {
        private readonly TestCaseRunResultBLL _runResultBll = new();
        private readonly TestCaseRunHistoryEntityBLL _runHistoryBll = new();
        private readonly TestCaseCurrentRunningBLL _currentRunningBll = new();
        private readonly IBatchLockProcessor _batchLockProcessor = new BatchLockProcessor();

        /* P1-B4: healedStepNos 按 runGuid 缓存（静态，跨实例共享）。
         * 生命周期：retry 成功时 RecordHealedStep 写入 → FinalizeAsync 读取 → ClearHealedStepNos 清理。
         * ConcurrentDictionary + lock-per-key 保证线程安全。 */
        private static readonly ConcurrentDictionary<string, HashSet<int>> _healedStepNosByRunGuid = new();

        /* Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
         * Signal channel: TryCloseLoopAsync detects step failure → sets signal →
         * OrchestratorStepExecutor step loop checks HasEndRunSignal between steps →
         * breaks → ExecuteCaseAsync flows into EndRunAsync which performs the atomic
         * state transition (RunStatus=Finished + session release) and clears the signal.
         * Key=RunGuid, Value=isFailure (true=failure, false=success/end). */
        private static readonly ConcurrentDictionary<string, bool> _endRunSignal = new();

        /// <summary>
        /// P1-B4: 记录某 runGuid 下某个 stepNo 是通过 retry/自愈成功的。
        /// 由 OrchestratorStepExecutor 在 retry-success 分支调用。
        /// </summary>
        public static void RecordHealedStep(string runGuid, int stepNo)
        {
            if (string.IsNullOrEmpty(runGuid) || stepNo <= 0) return;
            var set = _healedStepNosByRunGuid.GetOrAdd(runGuid, _ => new HashSet<int>());
            lock (set)
            {
                set.Add(stepNo);
            }
            LogHelper.Info($"[ClosedLoop-B4] runGuid={runGuid}, recorded healed stepNo={stepNo}");
        }

        /// <summary>
        /// P1-B4 + Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine.
        /// Returns the list of healed step numbers for the given runGuid.
        /// Made public so EndRunAsync (in CaseExecutionOrchestrator) can read the healed
        /// step numbers and call AutoLockHealedStepsAsync before FinalizeAsync clears them.
        /// </summary>
        public static List<int> GetHealedStepNos(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return new List<int>();
            if (_healedStepNosByRunGuid.TryGetValue(runGuid, out var set))
            {
                lock (set)
                {
                    return set.ToList();
                }
            }
            return new List<int>();
        }

        private static List<int> TryGetHealedStepNos(string runGuid)
        {
            return GetHealedStepNos(runGuid);
        }

        /// <summary>
        /// P-Fix-AutoStepLockIncremental (R1 mitigation): Public read-only check for
        /// healed stepNos. Used by BatchLockProcessor.AutoLockSingleStepAsync to skip
        /// healed steps — they must go through the AutoLockHealedStepsAsync trial-period
        /// path (LockVersion=1 → 2) instead of being locked immediately.
        /// </summary>
        public static bool IsHealedStep(string runGuid, int stepNo)
        {
            if (string.IsNullOrEmpty(runGuid) || stepNo <= 0) return false;
            if (_healedStepNosByRunGuid.TryGetValue(runGuid, out var set))
            {
                lock (set)
                {
                    return set.Contains(stepNo);
                }
            }
            return false;
        }

        /// <summary>
        /// P1-B4 + Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine.
        /// Clears the healed-step cache for the given runGuid. Made public so
        /// EndRunAsync / AbortRunAsync (in CaseExecutionOrchestrator) can clear the
        /// cache explicitly after consuming the healed step numbers, ensuring no leak
        /// even when FinalizeAsync is not called (e.g., AbortRunAsync path).
        /// </summary>
        public static void ClearHealedStepNos(string runGuid)
        {
            _healedStepNosByRunGuid.TryRemove(runGuid, out _);
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
        /// Request the Orchestrator to end the run. Sets a signal that the
        /// OrchestratorStepExecutor step loop checks between steps. When the signal is
        /// set, the step loop breaks and ExecuteCaseAsync flows into EndRunAsync which
        /// performs the atomic state transition (RunStatus=Finished + session release).
        /// This replaces the old behavior where ClosedLoopService.FinalizeAsync directly
        /// modified RunStatus / deleted CurrentRunning / called AutoLock.
        /// </summary>
        public static void RequestEndRunAsync(string runGuid, bool isFailure)
        {
            if (string.IsNullOrEmpty(runGuid)) return;
            _endRunSignal.TryAdd(runGuid, isFailure);
            LogHelper.Info(
                $"[ClosedLoop-EndRunSignal] runGuid={runGuid}, signal set (isFailure={isFailure})");
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
        /// Check whether an end-run signal has been set for the given runGuid.
        /// Called by OrchestratorStepExecutor between steps. When true, the step loop
        /// breaks and lets ExecuteCaseAsync flow into EndRunAsync.
        /// </summary>
        public static bool HasEndRunSignal(string runGuid, out bool isFailure)
        {
            if (_endRunSignal.TryGetValue(runGuid, out isFailure))
            {
                return true;
            }
            isFailure = false;
            return false;
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
        /// Clear the end-run signal for the given runGuid. Called by EndRunAsync /
        /// AbortRunAsync after consuming the signal to prevent stale signals from
        /// affecting subsequent runs (the same runGuid could be reused per
        /// spec Change 5 — RunGuid is stable across RunHistory lifetime).
        /// </summary>
        public static void ClearEndRunSignal(string runGuid)
        {
            if (_endRunSignal.TryRemove(runGuid, out var isFailure))
            {
                LogHelper.Info(
                    $"[ClosedLoop-EndRunSignal] runGuid={runGuid}, signal cleared (was isFailure={isFailure})");
            }
        }

        public async Task TryCloseLoopAsync(string runGuid, string testSteps, string actualResult,
            long testCaseId, long environmentId)
        {
            bool shouldFinish = false;
            bool isFailure = false;

            if (!string.IsNullOrEmpty(testSteps) &&
                testSteps.TrimStart().StartsWith("end", StringComparison.OrdinalIgnoreCase))
            {
                shouldFinish = true;
                // P0 fix: end step 自身可能携带失败状态 (例如 Login 失败后 WriteFailedEndAndCleanup 写入的
                // end + actualResult={status:failed})，必须检查，否则 ClosedLoop 会把 login 失败标为 Success
                if (!string.IsNullOrEmpty(actualResult))
                {
                    string decodedActual = actualResult;
                    try { decodedActual = SecurityHelper.Base64Decoded(actualResult); } catch { }
                    if (decodedActual.Replace(" ", "")
                        .Contains("\"status\":\"failed\"", StringComparison.OrdinalIgnoreCase))
                    {
                        isFailure = true;
                        LogHelper.Info($"ClosedLoop: runGuid={runGuid}, end step reported failure");
                    }
                }
                LogHelper.Info($"ClosedLoop: runGuid={runGuid}, detected end step");
            }

            if (!shouldFinish && !string.IsNullOrEmpty(actualResult))
            {
                string decodedActual = actualResult;
                try { decodedActual = SecurityHelper.Base64Decoded(actualResult); } catch { }

                /* P-Fix-WarningEndRun (batch-failure A-family root cause):
                 * L1 verify warnings (NAV_URL_UNCHANGED etc.) are NON-TERMINAL by
                 * design — OrchestratorStepExecutor returns StepExecutionResult
                 * Status="warning" with the documented P-FailOpen intent that the
                 * case continues ("L1 误判返回 warning，case 继续执行下一步",
                 * StepExecutor L3262-L3266). The check below previously ended the
                 * run for ANY status that was not "passed", which contradicted
                 * P-FailOpen and silently aborted the whole case on the first
                 * warning: passed=0, failed=0, skipped=N-1, generic "No steps
                 * passed" summary with empty IssueSummary (~58 cases in batch
                 * 8b1c117c). Evidence: ExecutionTrace runGuid=063181d3 /
                 * f9f6734e — Phase3_Step1 L1_VERIFY_WARNING NAV_URL_UNCHANGED →
                 * end-run signal → all remaining steps skipped. */
                string compactActual = decodedActual.Replace(" ", "");
                bool isPassed = compactActual.Contains("\"status\":\"passed\"", StringComparison.OrdinalIgnoreCase);
                bool isWarning = compactActual.Contains("\"status\":\"warning\"", StringComparison.OrdinalIgnoreCase);

                if (!StepClassificationHelper.IsAuxiliaryStep(testSteps)
                    && !isPassed && !isWarning)
                {
                    shouldFinish = true;
                    isFailure = true;
                    LogHelper.Info($"ClosedLoop: runGuid={runGuid}, detected failed step: {testSteps}");
                }
            }

            if (!shouldFinish) return;

            /* Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
             * TryCloseLoopAsync no longer calls FinalizeAsync directly. Instead, it sets
             * a signal (_endRunSignal) that the Orchestrator's step loop checks between
             * steps. When the signal is set, the step loop breaks and ExecuteCaseAsync
             * flows into EndRunAsync which performs the atomic state transition
             * (RunStatus=Finished + session release) in a single method.
             *
             * Why: previously FinalizeAsync directly set RunStatus=Finished + deleted
             * CurrentRunning + called AutoLock, creating a window where RunStatus=Finished
             * but session_pool[runGuid] still existed (Phase4 hadn't run yet). The signal
             * mode ensures RunStatus=Finished and session release happen in the same
             * atomic method (EndRunAsync), eliminating the drift window. */
            RequestEndRunAsync(runGuid, isFailure);
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
        ///
        /// FinalizeAsync's state-transition responsibilities (RunStatus=Finished,
        /// CurrentRunning deletion, AutoLockPassedStepsAsync, AutoLockHealedStepsAsync)
        /// have been moved to Orchestrator.EndRunAsync to guarantee atomicity with
        /// session release. FinalizeAsync now only performs:
        ///   - B5 fix guard (skip if Recording — defensive)
        ///   - Failure detection (for sediment flush decision)
        ///   - Sediment flush (P-DefSed — case-end deferred sediment persistence)
        ///   - ClearHealedStepNos (defensive cleanup in finally)
        ///
        /// FinalizeAsync is called by EndRunAsync (for sediment flush) BEFORE
        /// FinalizeRunStatus sets RunStatus=Finished. The B5 fix guard passes because
        /// RunStatus is still Running at that point.
        ///
        /// TryCloseLoopAsync no longer calls FinalizeAsync (it sets _endRunSignal instead).
        /// </summary>
        public async Task FinalizeAsync(string runGuid, long testCaseId, long environmentId, bool knownFailure)
        {
            var runHistory = await _runHistoryBll.GetEntityByRunGuid(runGuid);
            /* B5 fix: 跳过 Finished + Recording 状态。
             * Recording 状态由 OrchestratorStepExecutor 在 step 失败时设置（recording 启用），
             * ClosedLoop 不应在 Recording 启动前把 RunStatus 标记为 Finished，
             * 否则前端轮询拿到 Finished → isRunActionLocked=false → 录制面板消失。
             *
             * Spec Change 4: state transition is now in EndRunAsync, so the Finished
             * guard here is defensive (EndRunAsync calls FinalizeAsync BEFORE setting
             * RunStatus=Finished, so RunStatus is Running when FinalizeAsync runs). */
            if (runHistory?.Data == null
                || runHistory.Data.RunStatus == TestCaseRunStatus.Finished
                || runHistory.Data.RunStatus == TestCaseRunStatus.Recording
                /* Task 2: FailedDiagnosticPending / FailedDiagnosticReady are terminal
                 * post-execution states (case already finished, browser session already
                 * released). ClosedLoop must NOT re-enter FinalizeAsync for these —
                 * the diagnostic flow (DiagnosticWorker) is asynchronous and does not
                 * re-open the case execution loop. */
                || runHistory.Data.RunStatus == TestCaseRunStatus.FailedDiagnosticPending
                || runHistory.Data.RunStatus == TestCaseRunStatus.FailedDiagnosticReady)
                return;

            var allStepResults = await _runResultBll.GetList(
                new TestCaseRunResultListParam { RunGuid = runGuid });

            bool isFailure = knownFailure;

            // P0 fix: 防御性检查 — 即使 knownFailure=false，也要扫描所有 RunResult（包括 end/login 等辅助步骤），
            // 因为 WriteFailedEndAndCleanup 会写入 testSteps="end" + actualResult={status:failed}，
            // 而 IsAuxiliaryStep("end")=true 会把这条记录排除，导致失败被漏检 → 误标 Success
            if (!isFailure && allStepResults.Data != null && allStepResults.Data.Any())
            {
                isFailure = allStepResults.Data.Any(t =>
                {
                    try
                    {
                        var decoded = SecurityHelper.Base64Decoded(t.ActualResult ?? "");
                        return decoded.Replace(" ", "")
                            .Contains("\"status\":\"failed\"", StringComparison.OrdinalIgnoreCase);
                    }
                    catch { return false; }
                });
                if (isFailure)
                {
                    LogHelper.Info($"ClosedLoop: runGuid={runGuid}, detected failed status in RunResults (defensive scan)");
                }
            }

            if (!isFailure && allStepResults.Data != null && allStepResults.Data.Any())
            {
                isFailure = allStepResults.Data.Any(t =>
                    !StepClassificationHelper.IsAuxiliaryStep(t.TestSteps ?? string.Empty)
                    && !SecurityHelper.Base64Decoded(t.ActualResult ?? "").Replace(" ", "")
                        .Contains("\"status\":\"passed\"", StringComparison.OrdinalIgnoreCase));
            }

            if (!isFailure && allStepResults.Data != null && allStepResults.Data.Any())
            {
                var startEntity = allStepResults.Data.FirstOrDefault(t =>
                    t.TestSteps != null &&
                    t.TestSteps.StartsWith("start", StringComparison.OrdinalIgnoreCase));
                if (startEntity != null)
                {
                    int idx = startEntity.TestSteps.IndexOf(":", StringComparison.OrdinalIgnoreCase);
                    if (idx >= 0)
                    {
                        int expectedCount = startEntity.TestSteps.Substring(idx + 1).Trim().ParseToInt();
                        // expectedCount 是总步骤数（含 start/end/login 等辅助步骤），
                        // actualCount 也应使用总步骤数对比，避免辅助步骤被排除后误判 actualCount < expectedCount
                        int actualCount = allStepResults.Data.Count;
                        if (actualCount < expectedCount)
                            isFailure = true;
                    }
                }
            }

            /* Spec: single-owner-session-lifecycle/spec.md Change 4 — Atomic State Machine
             * State transition (RunStatus=Finished, RunResult, EndRunTime, PostResult),
             * CurrentRunning deletion, AutoLockPassedStepsAsync, ConsolidateAsync, and
             * AutoLockHealedStepsAsync have been REMOVED from FinalizeAsync. They now
             * live in Orchestrator.EndRunAsync which guarantees atomicity with session
             * release (Phase4_CloseBrowser runs BEFORE RunStatus=Finished in EndRunAsync).
             *
             * FinalizeAsync is now called by EndRunAsync (BEFORE FinalizeRunStatus sets
             * RunStatus=Finished) for sediment flush only. See EndRunAsync in
             * CaseExecutionOrchestrator.cs for the new state-transition + AutoLock flow. */

            /* P1-B4: AutoLockHealedStepsAsync has been moved to EndRunAsync. FinalizeAsync
             * still clears the healed-step cache in finally to avoid memory leaks across
             * runs (defensive — EndRunAsync calls AutoLockHealedStepsAsync BEFORE calling
             * FinalizeAsync, so the healed step numbers have already been consumed). */

            /* P-DefSed (P-Fix-DeferredSediment): Flush pending sediments at case end.
             * - Success: FlushAll (all passing steps' intent_hints are trustworthy)
             * - Failure: FlushUntilSuspectWindow(N) where N = failed step number
             *   (steps after N-5 are suspicious of silent false-pass contamination)
             * Verify steps: expected field cleared (page-state-dependent, must not cache) */
            try
            {
                int pendingCount = CaseSedimentContext.GetPendingCount(runGuid);
                if (pendingCount > 0)
                {
                    var capBll = new CapabilityLearnedBLL();
                    if (!isFailure)
                    {
                        await CaseSedimentContext.FlushAllAsync(runGuid, async entry =>
                        {
                            string cleanJson = CleanVerifyExpectedField(entry);
                            return await SedimentEntryAsync(capBll, entry, cleanJson);
                        });
                    }
                    else
                    {
                        int failedStepNo = FindFailedStepNo(allStepResults?.Data);
                        LogHelper.Info(
                            $"[ClosedLoop-DefSed] runGuid={runGuid}, case failed at Step{failedStepNo}, " +
                            $"will sediment steps <= {failedStepNo - CaseSedimentContext.SUSPECT_WINDOW} " +
                            $"(suspect window={CaseSedimentContext.SUSPECT_WINDOW}), pending={pendingCount}");
                        await CaseSedimentContext.FlushUntilSuspectWindowAsync(runGuid, failedStepNo, async entry =>
                        {
                            string cleanJson = CleanVerifyExpectedField(entry);
                            return await SedimentEntryAsync(capBll, entry, cleanJson);
                        });
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[ClosedLoop-DefSed] flush failed: runGuid={runGuid}, {ex.Message}");
            }
            finally
            {
                /* Clear pending sediments regardless of flush outcome (avoid memory leak) */
                CaseSedimentContext.ClearContext(runGuid);
                /* P1-B4: clear healed-step cache (defensive — EndRunAsync already consumed
                 * them via AutoLockHealedStepsAsync before calling FinalizeAsync). */
                ClearHealedStepNos(runGuid);
            }
        }

        /// <summary>
        /// Creates an OrchestratorMcpService from GlobalContext.Configuration (the
        /// static accessor used throughout the codebase, e.g., PostTestCaseToAIAgentJob
        /// constructor).
        ///
        /// Returns null if MCP endpoint is not configured (non-fatal).
        ///
        /// Note: ClosedLoopService is instantiated with `new ClosedLoopService()` (no DI),
        /// so we can't inject IConfiguration. GlobalContext.Configuration is set at
        /// startup (Startup.cs L253) and is the established pattern for accessing
        /// config from non-DI services (see CliRunBLL.cs L686).
        ///
        /// Retained as a pattern reference (Spec: closed-loop-session-release-decoupling
        /// Change 1 — ClosedLoopService no longer releases Python session_pool entries).
        /// </summary>
        private static OrchestratorMcpService CreateClosedLoopMcpService()
        {
            try
            {
                var configuration = GlobalContext.Configuration;
                var mcpBaseUrl = configuration?["Orchestrator:MCP:BaseUrl"] ?? "";
                var oneformaMcpEndpoint = configuration?["Orchestrator:MCP:OneFormaMcpEndpoint"] ?? "";

                if (string.IsNullOrEmpty(mcpBaseUrl))
                {
                    /* MCP not configured — common in test environments. */
                    LogHelper.Info(
                        "[ClosedLoop] Orchestrator:MCP:BaseUrl not configured, skipping MCP service creation");
                    return null;
                }

                return new OrchestratorMcpService(
                    playwrightMcpEndpoint: $"{mcpBaseUrl.TrimEnd('/')}/api/mcp",
                    oneformaMcpEndpoint: oneformaMcpEndpoint);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[ClosedLoop] Failed to create McpService (non-fatal): {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// P-DefSed: Find the failed step number from RunResult list.
        /// TestCaseRunResultEntity has no StepNo column — use 1-based index in
        /// BaseCreateTime order as step number (matches execution order).
        /// Returns int.MaxValue if not found (flush nothing — defensive).
        /// </summary>
        private static int FindFailedStepNo(List<TestCaseRunResultEntity> results)
        {
            if (results == null || results.Count == 0) return int.MaxValue;
            /* Sort by BaseCreateTime to ensure 1-based index = execution order */
            var ordered = results.OrderBy(r => r.BaseCreateTime).ToList();
            for (int i = 0; i < ordered.Count; i++)
            {
                try
                {
                    var decoded = SecurityHelper.Base64Decoded(ordered[i].ActualResult ?? "");
                    if (decoded.Replace(" ", "")
                        .Contains("\"status\":\"failed\"", StringComparison.OrdinalIgnoreCase))
                    {
                        return i + 1; /* 1-based */
                    }
                }
                catch { }
            }
            return int.MaxValue;
        }

        /// <summary>
        /// P-DefSed: Clear the "expected" field from verify step's IntentHintJson.
        /// Expected values are page-state-dependent (e.g., row count, current value)
        /// and must not be cached — verify_runtime should re-parse from step.Action
        /// each time. Only applies to action="verify".
        /// </summary>
        private static string CleanVerifyExpectedField(PendingSediment entry)
        {
            if (!entry.IsVerifyAction || string.IsNullOrEmpty(entry.IntentHintJson))
                return entry.IntentHintJson;
            try
            {
                var obj = Newtonsoft.Json.Linq.JObject.Parse(entry.IntentHintJson);
                /* Remove expected-value fields that are page-state-dependent */
                var removed = new List<string>();
                foreach (var key in new[] { "expected", "expectation", "value" })
                {
                    if (obj.Remove(key)) removed.Add(key);
                }
                /* Also clear nested target.expected */
                var target = obj["target"] as Newtonsoft.Json.Linq.JObject;
                if (target != null && target.Remove("expected")) removed.Add("target.expected");
                if (removed.Count > 0)
                {
                    LogHelper.Info(
                        $"[ClosedLoop-DefSed] Step{entry.StepNo} verify: cleared expected fields " +
                        $"[{string.Join(",", removed)}] from sediment (page-state-dependent)");
                }
                return obj.ToString(Newtonsoft.Json.Formatting.None);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[ClosedLoop-DefSed] Step{entry.StepNo} verify: failed to clean expected " +
                    $"field (non-fatal, using original): {ex.Message}");
                return entry.IntentHintJson;
            }
        }

        /// <summary>
        /// P-DefSed: Call UpsertVerifiedRunAsync with the (possibly cleaned) intent hint.
        /// </summary>
        private static async Task<bool> SedimentEntryAsync(
            CapabilityLearnedBLL capBll, PendingSediment entry, string intentHintJson)
        {
            var result = await capBll.UpsertVerifiedRunAsync(
                entry.Project,
                entry.Context,
                entry.Action,
                entry.TargetType,
                intentHintJson,
                templateHash: entry.TemplateHash);
            if (result.Tag == 1)
            {
                LogHelper.Info(
                    $"[ClosedLoop-DefSed] Step{entry.StepNo} sedimented | " +
                    $"project={entry.Project} ctx={entry.Context}/act={entry.Action}/tt={entry.TargetType}");
                return true;
            }
            LogHelper.Warn(
                $"[ClosedLoop-DefSed] Step{entry.StepNo} sediment failed: {result.Message}");
            return false;
        }
    }
}
