using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    public class FailureContextService
    {
        private readonly TestCaseRunHistoryEntityBLL _runHistoryBLL;
        private readonly ExecutionTraceBLL _executionTraceBLL;
        private readonly TestCaseRunResultBLL _runResultBLL;
        private readonly CapabilityGapBLL _capabilityGapBll;

        public FailureContextService() : this(null, null, null, null) { }

        /// <summary>测试用：允许注入 mock 依赖</summary>
        internal FailureContextService(
            TestCaseRunHistoryEntityBLL runHistoryBll,
            ExecutionTraceBLL executionTraceBll,
            TestCaseRunResultBLL runResultBll,
            CapabilityGapBLL capabilityGapBll)
        {
            _runHistoryBLL = runHistoryBll ?? new TestCaseRunHistoryEntityBLL();
            _executionTraceBLL = executionTraceBll ?? new ExecutionTraceBLL();
            _runResultBLL = runResultBll ?? new TestCaseRunResultBLL();
            _capabilityGapBll = capabilityGapBll ?? new CapabilityGapBLL();
        }

        public async Task<FailureContext> GetFailureContextAsync(long testCaseId, long suiteId)
            => await GetFailureContextAsync(testCaseId, suiteId, projectId: 0, errorPattern: null);

        /// <summary>
        /// P1: 扩展查询入口。
        ///
        /// 在原有"同 TestCaseId 历史 IssueSummary"基础上，新增"同 Project + 同 ErrorPattern"跨 case 查询：
        /// - 同 TestCaseId 优先（强语义关联，专属本 case 的失败历史）
        /// - 同 Project + 同 ErrorPattern 兜底（跨 case 复用，同类失败教训）
        ///
        /// 这样即使新 case 首次运行没有同 TestCaseId 历史，也能从同项目的同类失败中学到教训。
        /// </summary>
        /// <param name="projectId">项目 ID（0 表示不启用跨 case 查询）</param>
        /// <param name="errorPattern">错误模式签名（可选，为空则按 Project 聚合 topN）</param>
        public async Task<FailureContext> GetFailureContextAsync(
            long testCaseId, long suiteId, long projectId, string errorPattern = null)
        {
            var context = new FailureContext();

            try
            {
                var runHistories = await _runHistoryBLL.GetList(new TestCaseRunHistoryParam
                {
                    TestCaseId = testCaseId,
                    SuiteId = suiteId
                });

                if (runHistories?.Data == null || !runHistories.Data.Any())
                    return context;

                var lastRun = runHistories.Data
                    .Where(r => r.RunStatus == TestCaseRunStatus.Finished && r.RunResult == TestCaseRunResult.Failure)
                    .OrderByDescending(r => r.BaseCreateTime)
                    .FirstOrDefault();

                if (lastRun == null)
                    return context;

                context.PreviousRunGuid = lastRun.RunGuid;
                context.PreviousFailureSummary = lastRun.IssueSummary ?? string.Empty;

                /* P1: 跨 case 复用 — 同 Project + 同 ErrorPattern 的失败教训
                 * 注入位置：PreviousFailureSummary 之后追加 [CrossCaseKnownGaps] 段
                 * 来源：CapabilityGap 表（GapType=0 AutoHealPattern 或 GapType=2 BuilderFailure）
                 * 上限：topN=3 条，每条 500 字符（CapabilityGapBLL 内部截断） */
                if (projectId > 0)
                {
                    try
                    {
                        string projectKey = $"pid_{projectId}";
                        string crossCaseClue = await _capabilityGapBll.GetAuditClueForPromptAsync(
                            projectKey, context: null, errorPattern: errorPattern, topN: 3);
                        if (!string.IsNullOrWhiteSpace(crossCaseClue))
                        {
                            /* 追加到 PreviousFailureSummary 末尾，标记来源 */
                            string crossCaseSection = $"\n[CrossCaseKnownGaps]\n{crossCaseClue}";
                            /* 整体截断到 2000 字符，防止 prompt 过长 */
                            const int MaxSummaryLen = 2000;
                            if (context.PreviousFailureSummary.Length + crossCaseSection.Length > MaxSummaryLen)
                            {
                                int remain = MaxSummaryLen - context.PreviousFailureSummary.Length;
                                if (remain > 50)
                                {
                                    crossCaseSection = crossCaseSection.Substring(0, remain - 10) + "...";
                                }
                                else
                                {
                                    crossCaseSection = string.Empty;
                                }
                            }
                            if (!string.IsNullOrEmpty(crossCaseSection))
                            {
                                context.PreviousFailureSummary += crossCaseSection;
                                LogHelper.Info(
                                    $"[FailureContext] CrossCase gap injected: testCaseId={testCaseId}, " +
                                    $"projectId={projectId}, errorPattern='{errorPattern}'");
                            }
                        }
                    }
                    catch (Exception gapEx)
                    {
                        LogHelper.Warn(
                            $"[FailureContext] CrossCase gap query failed (non-critical): {gapEx.Message}");
                    }
                }

                var lastFailureTrace = await _executionTraceBLL.GetLastFailureTraceAsync(testCaseId, suiteId);
                if (lastFailureTrace?.Data != null)
                {
                    context.PreviousFailurePhase = lastFailureTrace.Data.Phase ?? string.Empty;
                    context.PreviousFailureDetails = lastFailureTrace.Data.ErrorMessage ?? string.Empty;
                }

                var runResults = await _runResultBLL.GetList(new TestCaseRunResultListParam
                {
                    TestCaseId = testCaseId
                });
                if (runResults?.Data != null)
                {
                    var failedSteps = runResults.Data
                        .Where(r => r.RunGuid == lastRun.RunGuid && !string.IsNullOrEmpty(r.ActualResult))
                        .Where(r =>
                        {
                            try
                            {
                                var decoded = SecurityHelper.Base64Decoded(r.ActualResult);
                                return !decoded.Replace(" ", "").Contains("\"status\":\"passed\"");
                            }
                            catch { return false; }
                        })
                        .Select(r => new FailedStepInfo
                        {
                            StepNo = r.TestSteps ?? string.Empty,
                            ErrorMessage = ExtractErrorMessage(r.ActualResult)
                        })
                        .ToList();

                    context.PreviousFailedSteps = failedSteps;
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"Failed to get failure context for testCaseId={testCaseId}, suiteId={suiteId}: {ex.Message}");
            }

            return context;
        }

        private string ExtractErrorMessage(string base64ActualResult)
        {
            try
            {
                var decoded = SecurityHelper.Base64Decoded(base64ActualResult);
                var json = Newtonsoft.Json.JsonConvert.DeserializeObject<Dictionary<string, object>>(decoded);
                if (json.TryGetValue("error", out var error))
                    return error?.ToString() ?? string.Empty;
                return string.Empty;
            }
            catch
            {
                return string.Empty;
            }
        }
    }

    public class FailureContext
    {
        public string PreviousRunGuid { get; set; } = string.Empty;
        public string PreviousFailureSummary { get; set; } = string.Empty;
        public string PreviousFailurePhase { get; set; } = string.Empty;
        public string PreviousFailureDetails { get; set; } = string.Empty;
        public List<FailedStepInfo> PreviousFailedSteps { get; set; } = new List<FailedStepInfo>();

        public bool HasFailureContext => !string.IsNullOrEmpty(PreviousFailureSummary)
            || !string.IsNullOrEmpty(PreviousFailurePhase)
            || !string.IsNullOrEmpty(PreviousFailureDetails)
            || PreviousFailedSteps.Any();
    }

    public class FailedStepInfo
    {
        public string StepNo { get; set; } = string.Empty;
        public string ErrorMessage { get; set; } = string.Empty;
    }
}
