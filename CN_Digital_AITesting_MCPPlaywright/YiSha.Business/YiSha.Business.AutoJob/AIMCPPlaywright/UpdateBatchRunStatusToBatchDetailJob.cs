using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util.Extension;
using Newtonsoft.Json.Linq;
using Newtonsoft.Json;
using Microsoft.Extensions.DependencyInjection;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    public class UpdateBatchRunStatusToBatchDetailJob : IJobTask, IJobWithPendingWorkCheck
    {
        BatchRunBLL batchRunBLL = new BatchRunBLL();
        AIWorkFlowBLL aiWorkFlowBLL = new AIWorkFlowBLL();
        TestCaseRunHistoryEntityBLL testCaseRunHistoryEntityBLL = new TestCaseRunHistoryEntityBLL();
        TestCaseBLL testCaseBLL = new TestCaseBLL();

        /// <summary>
        /// P1 修复：检查是否有未完成的 BatchRun（避免无工作时空转写 DB）
        /// </summary>
        /// <returns>true=有 NoRun 状态的 BatchRun；false=无待处理</returns>
        public async Task<bool> HasPendingWork()
        {
            try
            {
                var batchRunningList = await batchRunBLL.GetList(new BatchRunListParam() { RunStatus = TestCaseRunStatus.NoRun });
                return batchRunningList?.Data != null && batchRunningList.Data.Count > 0;
            }
            catch
            {
                // 查询失败时保守返回 true，让 Start() 兜底处理
                return true;
            }
        }

        public async Task<TData> Start()
        {
            try
            {
                TData obj = new TData();
                var batchRunningList = await batchRunBLL.GetList(new BatchRunListParam() { RunStatus = TestCaseRunStatus.NoRun });
                if (batchRunningList != null && batchRunningList.Data != null && batchRunningList.Data.Count > 0)
                {
                    foreach (var item in batchRunningList.Data)
                    {
                        //根据BatchId获取所选Module下的Locked的TestCaseRunHistoryEntity表的所有记录。
                        //如果所有case都已运行完，则更新BatchRun表的RunStatus为已完成。调用AI工作流分析Category
                        var testCaseList = await batchRunBLL.GetTestCaseRunHistoryByBatch(item.Id.ParseToString(), item.EnvironmentId.ParseToString());
                        if (testCaseList != null && testCaseList.Data != null && testCaseList.Data.Count > 0)
                        {
                            if (testCaseList.Data.All(x => x.RunStatus == (int)TestCaseRunStatus.Finished))
                            {
                                item.RunStatus = TestCaseRunStatus.Finished;
                                var workFlowEntityList = await aiWorkFlowBLL.GetList(new AIWorkFlowListParam());
                                var workFlowEntity = workFlowEntityList.Data
                                    .Where(entity => entity.ProjectId == item.ProjectId && entity.WorkFlowEnum == WorkFlowEnum.AnalyzeCaseProblemCategory)
                                    .FirstOrDefault();
                                var WorkFlowHelper = new DifyWorkFlowHelper(workFlowEntity.BaseUrl, workFlowEntity.ApiKey);
                                Dictionary<string, string> inputDIC = new()
                                {
                                    { "batchId", item.Id.ParseToString() },
                                    { "environmentId", item.EnvironmentId.ParseToString() }
                                };
                                var postResult = await WorkFlowHelper.CallWorkFlow(new DefyTestCaseWorkFlowRequest()
                                {
                                    response_mode = "blocking",
                                    user = "ai",
                                    inputs = inputDIC
                                });
                                if (postResult.Status.ToLower() == "ok" && postResult.ResponseStr.Contains("outputs"))
                                {
                                    JObject jsonObject = JObject.Parse(postResult.ResponseStr);
                                    JToken outputToken = jsonObject.SelectToken("data.outputs.output");
                                    if (outputToken != null)
                                    {
                                        var base64Result = outputToken.ToString();
                                        string output = SecurityHelper.Base64Decoded(base64Result);
                                        var list = JsonConvert.DeserializeObject<List<CaseCategoryAiFlowOutput>>(output);
                                        foreach (var testcaseHistory in list)
                                        {
                                            var testcase = await testCaseRunHistoryEntityBLL.GetEntity(testcaseHistory.Id);
                                            if (testcase != null && testcase.Data != null)
                                            {
                                                testcase.Data.ProblemCategory = testcaseHistory.ProblemCategory;
                                                await testCaseRunHistoryEntityBLL.SaveForm(testcase.Data);
                                            }
                                        }
                                    }
                                }

                                await batchRunBLL.SaveForm(item);

                                // P1-PrecheckAudit (2026-09-03): batch finished — compute the
                                // precheck false-positive (FP) rate BEFORE the webhook so the
                                // alert payload and the webhook carry the same numbers.
                                var precheckAudit = await ComputePrecheckAuditAsync(item, testCaseList.Data);
                                if (precheckAudit != null)
                                {
                                    if (precheckAudit.ShouldAlert)
                                    {
                                        LogHelper.Warn(
                                            $"[PrecheckAudit] BatchRunId={item.Id}: precheck FP rate {precheckAudit.FpRate:P1} " +
                                            $"({precheckAudit.FalsePositives}/{precheckAudit.PrecheckPassed} precheck-passed cases FAILED at runtime) " +
                                            $"— FP TestCaseIds=[{string.Join(",", precheckAudit.FpTestCaseIds)}]. " +
                                            $"Likely app UI drift or precheck over-optimism; run precheck-reliability-audit to confirm.");

                                        // Persist the alert as DebugInfo so it is visible in the
                                        // platform (fire-and-forget, same pattern as the finalize job).
                                        var capturedBatchId = item.Id;
                                        var capturedFpIds = string.Join(",", precheckAudit.FpTestCaseIds);
                                        var capturedFpRate = precheckAudit.FpRate;
                                        var capturedFpCount = precheckAudit.FalsePositives;
                                        var capturedPassed = precheckAudit.PrecheckPassed;
                                        _ = System.Threading.Tasks.Task.Run(async () =>
                                        {
                                            try
                                            {
                                                var debugBll = new YiSha.Business.AIMCPPlaywright.DebugInfoBLL();
                                                await debugBll.SaveDebugInfoAsync(0, new List<YiSha.Entity.AIMCPPlaywright.DebugInfoEntry>
                                                {
                                                    YiSha.Entity.AIMCPPlaywright.DebugInfoCollector.ExecutionFailed(
                                                        reason: $"PrecheckAudit ALERT: FP rate {capturedFpRate:P1} ({capturedFpCount}/{capturedPassed} precheck-passed cases failed at runtime), BatchRunId={capturedBatchId}",
                                                        testCaseId: precheckAudit.FpTestCaseIds.FirstOrDefault(),
                                                        suggestion: "Precheck marked these cases as passed but they failed at runtime. Run the precheck-reliability-audit skill to confirm app UI drift, then regenerate affected cases.",
                                                        actualValue: $"FP TestCaseIds=[{capturedFpIds}]")
                                                }, null);
                                            }
                                            catch (Exception exDebug)
                                            {
                                                LogHelper.Error($"DebugInfo save failed for PrecheckAudit alert: {exDebug.Message}");
                                            }
                                        });
                                    }
                                    else
                                    {
                                        LogHelper.Info(
                                            $"[PrecheckAudit] BatchRunId={item.Id}: precheck FP rate {precheckAudit.FpRate:P1} " +
                                            $"({precheckAudit.FalsePositives}/{precheckAudit.PrecheckPassed}) — within tolerance, no alert");
                                    }
                                }

                                await SendBatchCompletionWebhookAsync(item, testCaseList.Data, precheckAudit);
                            }
                        }
                    }
                }
                else
                {
                    obj.Message = "没找到正在运行的BatchRun";
                }
                obj.Tag = 1;
                return obj;
            }
            catch (Exception ex)
            {
                Console.WriteLine(ex.ToString());
                LogHelper.Error($"UpdateBatchRunStatusToBatchDetailJob error: {ex.Message}");
                return new TData { Tag = 0, Message = "An error occurred: " + ex.Message };
            }
        }

        private async Task SendBatchCompletionWebhookAsync(YiSha.Entity.AIMCPPlaywright.BatchRunEntity batchRun, List<Model.Result.AIMCPPlaywright.TestCaseRunHistory.TestCaseRunHistoryLockedOutput> testCases, PrecheckAuditResult precheckAudit = null)
        {
            if (string.IsNullOrWhiteSpace(batchRun.CallbackUrl))
            {
                return;
            }

            try
            {
                var scopeFactory = GlobalContext.ServiceProvider?.GetService<Microsoft.Extensions.DependencyInjection.IServiceScopeFactory>();
                if (scopeFactory == null)
                {
                    LogHelper.Error("IServiceScopeFactory is not available");
                    return;
                }
                using var scope = scopeFactory.CreateScope();
                var webhookService = scope.ServiceProvider.GetService<WebhookService>();
                if (webhookService == null)
                {
                    LogHelper.Error("WebhookService is not registered in DI container");
                    return;
                }

                var totalCases = testCases.Count;
                var passedCases = testCases.Count(x => x.RunResult == (int)TestCaseRunResult.Success);
                var failedCases = testCases.Count(x => x.RunResult == (int)TestCaseRunResult.Failure);

                var payload = JsonConvert.SerializeObject(new
                {
                    batchRunId = batchRun.Id.ParseToString(),
                    status = TestCaseRunStatus.Finished.ToString(),
                    totalCases,
                    passedCases,
                    failedCases,
                    // P1-PrecheckAudit: precheck reliability KPIs so webhook consumers
                    // see precheck/runtime disagreement without an extra DB query.
                    precheckPassed = precheckAudit?.PrecheckPassed,
                    precheckFalsePositives = precheckAudit?.FalsePositives,
                    precheckFpRate = precheckAudit != null ? Math.Round(precheckAudit.FpRate, 4) : (double?)null
                });

                var apiKeySecret = GlobalContext.SystemConfig?.ApiKeySecret ?? string.Empty;
                await webhookService.SendWebhookAsync(batchRun.CallbackUrl, payload, apiKeySecret);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"SendBatchCompletionWebhookAsync error: {ex.Message}");
            }
        }

        #region Precheck FP Audit

        /// <summary>
        /// Alert when >= 10% of precheck-passed cases failed at runtime, with a
        /// minimum sample of 5 precheck-passed cases (small batches produce noisy
        /// rates — 1/4 = 25% would be a false alarm).
        /// </summary>
        internal const double PrecheckFpRateAlertThreshold = 0.10;
        internal const int PrecheckFpMinSampleForAlert = 5;

        /// <summary>
        /// P1-PrecheckAudit (2026-09-03): compute precheck false-positive stats for
        /// one finished batch run. A false positive (FP) = a case whose
        /// TestCaseEntity.PrecheckResult is "passed" but whose run history verdict
        /// is Failure. A high FP rate means the precheck is lying (over-optimistic)
        /// — typically caused by app UI drift (precheck probes a stale view) or by
        /// precheck only executing the first N steps. Non-blocking: any DB error
        /// logs and returns null so batch completion is never delayed.
        /// </summary>
        private async Task<PrecheckAuditResult> ComputePrecheckAuditAsync(
            YiSha.Entity.AIMCPPlaywright.BatchRunEntity batchRun,
            List<Model.Result.AIMCPPlaywright.TestCaseRunHistory.TestCaseRunHistoryLockedOutput> testCases)
        {
            try
            {
                if (testCases == null || testCases.Count == 0)
                {
                    return null;
                }

                var testCaseIds = testCases
                    .Select(t => t.TestCaseId.ToString())
                    .Distinct()
                    .ToList();
                var caseListResult = await testCaseBLL.GetList(new TestCaseListParam { TestCaseIds = testCaseIds });
                var precheckById = new Dictionary<long, string>();
                if (caseListResult?.Data != null)
                {
                    foreach (var testCase in caseListResult.Data)
                    {
                        if (testCase.Id.HasValue)
                        {
                            precheckById[testCase.Id.Value] = string.IsNullOrEmpty(testCase.PrecheckResult)
                                ? "not_run"
                                : testCase.PrecheckResult;
                        }
                    }
                }

                var runRows = testCases.Select(t => (t.TestCaseId, t.RunResult));
                return ComputePrecheckAudit(runRows, precheckById);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[PrecheckAudit] BatchRunId={batchRun.Id}: audit computation failed: {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// Pure FP-rate computation, extracted so unit tests can verify the
        /// classification without the AutoJob + DB stack (same pattern as
        /// UpdateTestCaseRunResultToBatchDetailJob.EvaluateFinalOutcome).
        ///
        /// Classification rules:
        ///   - Cases missing from precheckByTestCaseId (deleted entity) or with an
        ///     empty PrecheckResult are treated as "not_run" and excluded from the
        ///     FP denominator — an unprechecked case cannot be a precheck FP.
        ///   - Only RunResult == Failure counts as an FP. Runtime Blocked is NOT a
        ///     false positive: Blocked cases are skipped by the scheduler (e.g.
        ///     never-started concurrency starvation), so the precheck never
        ///     contradicted them.
        /// </summary>
        internal static PrecheckAuditResult ComputePrecheckAudit(
            IEnumerable<(long TestCaseId, int RunResult)> runRows,
            IReadOnlyDictionary<long, string> precheckByTestCaseId)
        {
            var result = new PrecheckAuditResult();
            foreach (var (testCaseId, runResult) in runRows ?? Array.Empty<(long, int)>())
            {
                result.TotalCases++;
                var precheck = precheckByTestCaseId != null && precheckByTestCaseId.TryGetValue(testCaseId, out var value) && !string.IsNullOrEmpty(value)
                    ? value
                    : "not_run";
                if (precheck != "passed")
                {
                    result.PrecheckNotPassed++;
                    continue;
                }
                result.PrecheckPassed++;
                if (runResult == (int)TestCaseRunResult.Failure)
                {
                    result.FalsePositives++;
                    result.FpTestCaseIds.Add(testCaseId);
                }
            }
            result.FpRate = result.PrecheckPassed > 0
                ? (double)result.FalsePositives / result.PrecheckPassed
                : 0.0;
            result.ShouldAlert = result.PrecheckPassed >= PrecheckFpMinSampleForAlert
                && result.FpRate >= PrecheckFpRateAlertThreshold;
            return result;
        }

        /// <summary>
        /// Precheck reliability KPIs for one batch run. FpRate = FalsePositives /
        /// PrecheckPassed (0 when no precheck-passed cases — no division by zero).
        /// </summary>
        internal sealed class PrecheckAuditResult
        {
            public int TotalCases { get; set; }
            /// <summary>Cases with PrecheckResult == "passed".</summary>
            public int PrecheckPassed { get; set; }
            /// <summary>Cases with PrecheckResult in (failed / skipped / not_run / missing).</summary>
            public int PrecheckNotPassed { get; set; }
            /// <summary>Precheck-passed cases that FAILED at runtime (the false positives).</summary>
            public int FalsePositives { get; set; }
            public double FpRate { get; set; }
            public bool ShouldAlert { get; set; }
            public List<long> FpTestCaseIds { get; set; } = new List<long>();
        }

        #endregion

        public class CaseCategoryAiFlowOutput
        {
            public long Id { get; set; }
            public string Module { get; set; }
            public string TestName { get; set; }
            public string IssueSummary { get; set; }
            public string ProblemCategory { get; set; }
        }
    }
}
