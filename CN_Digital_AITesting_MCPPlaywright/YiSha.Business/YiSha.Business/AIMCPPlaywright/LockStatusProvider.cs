using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    public class LockStatusProvider : ILockStatusProvider
    {
        private readonly TestCaseBLL _testCaseBLL;
        private readonly TestCaseRunResultBLL _testCaseRunResultBLL;
        private readonly LockTestCaseQueryService _lockTestCaseQueryService;

        public LockStatusProvider(TestCaseBLL testCaseBLL, TestCaseRunResultBLL testCaseRunResultBLL)
        {
            _testCaseBLL = testCaseBLL;
            _testCaseRunResultBLL = testCaseRunResultBLL;
            _lockTestCaseQueryService = new LockTestCaseQueryService();
        }

        public async Task<TData<StepLockStatusResult>> GetStepLockStatusAsync(long testCaseId, long suiteId = 0)
        {
            var result = new TData<StepLockStatusResult>();
            try
            {
                var testCaseEntity = await _testCaseBLL.GetEntity(testCaseId);
                var lockedRecords = await _lockTestCaseQueryService.GetLockedStepsLightweight(testCaseId, suiteId);

                int totalStepCount = 0;
                if (testCaseEntity.Data != null && !string.IsNullOrEmpty(testCaseEntity.Data.TestStepComplete))
                {
                    try
                    {
                        var decoded = SecurityHelper.Base64Decoded(testCaseEntity.Data.TestStepComplete);
                        var jToken = Newtonsoft.Json.Linq.JToken.Parse(decoded);
                        totalStepCount = jToken["steps"]?.Count() ?? 0;
                    }
                    catch
                    {
                        totalStepCount = 0;
                    }
                }

                /* Tier B: 未知步数时优先读本 Suite 的 RunHistory.IsLockQuery，不再读 Case.IsLockQuery */
                bool cachedIsLockQuery = false;
                if (suiteId > 0)
                {
                    try
                    {
                        var runHistoryBLL = new TestCaseRunHistoryEntityBLL();
                        var rhList = await runHistoryBLL.GetList(
                            new TestCaseRunHistoryParam { TestCaseId = testCaseId, SuiteId = suiteId });
                        var latestRh = rhList?.Data?
                            .OrderByDescending(h => h.BaseModifyTime)
                            .FirstOrDefault();
                        cachedIsLockQuery = latestRh?.IsLockQuery ?? false;
                    }
                    catch (Exception rhEx)
                    {
                        LogHelper.Warn($"[LockAudit] GetStepLockStatusAsync: Failed to read RunHistory.IsLockQuery for TestCaseId={testCaseId}, SuiteId={suiteId}: {rhEx.Message}");
                    }
                }

                bool computedIsLockQuery;
                if (totalStepCount <= 0)
                {
                    computedIsLockQuery = cachedIsLockQuery;
                    if (lockedRecords.Count > 0)
                    {
                        LogHelper.Warn($"[LockAudit] GetStepLockStatusAsync: TestCaseId={testCaseId}, SuiteId={suiteId} has no parsed steps but has {lockedRecords.Count} lock records. Keeping RunHistory IsLockQuery={computedIsLockQuery}.");
                    }
                }
                else
                {
                    computedIsLockQuery = lockedRecords.Count >= totalStepCount;
                }

                /* Tier B: 只回写本 Suite 的 RunHistory；不再写 TestCase.IsLockQuery */
                if (suiteId > 0 && computedIsLockQuery != cachedIsLockQuery)
                {
                    LogHelper.Warn($"[LockAudit] GetStepLockStatusAsync: Suite IsLockQuery mismatch TestCaseId={testCaseId}, SuiteId={suiteId}. Cached={cachedIsLockQuery}, Computed={computedIsLockQuery}. Updating RunHistory only.");
                    try
                    {
                        var testCaseRunHistoryBLL = new TestCaseRunHistoryEntityBLL();
                        await testCaseRunHistoryBLL.UpdateIsLockQueryBySuiteAsync(testCaseId, suiteId, computedIsLockQuery);
                    }
                    catch (Exception fixEx)
                    {
                        LogHelper.Error($"[LockAudit] GetStepLockStatusAsync: Failed to fix RunHistory.IsLockQuery for TestCaseId={testCaseId}, SuiteId={suiteId}: {fixEx.Message}", fixEx);
                    }
                }

                var stepLockInfoList = lockedRecords.Select(l => new StepLockInfo
                {
                    StepNo = l.StepNo,
                    TestSteps = l.TestSteps,
                    TestScript = l.TestScript
                }).ToList();

                var statusResult = new StepLockStatusResult
                {
                    AutoStepLock = testCaseEntity.Data?.AutoStepLock ?? true,
                    IsLockQuery = computedIsLockQuery,
                    TotalStepCount = totalStepCount,
                    LockedStepCount = lockedRecords.Count,
                    LockedSteps = stepLockInfoList
                };

                result.Data = statusResult;
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
            }
            return result;
        }

        public async Task<bool> IsFullyLockedAsync(long testCaseId, long suiteId = 0)
        {
            try
            {
                var lockRecords = await _lockTestCaseQueryService.GetList(
                    new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });
                var lockedStepCount = lockRecords.Count(l => l.IsStepLock);

                if (lockedStepCount == 0)
                    return false;

                int actualTestStepCount = 0;
                try
                {
                    var runResultList = await _testCaseRunResultBLL.GetList(
                        new TestCaseRunResultListParam { TestCaseId = testCaseId, SuiteId = suiteId });
                    if (runResultList?.Data != null)
                    {
                        actualTestStepCount = runResultList.Data
                            .Count(r => !string.IsNullOrEmpty(r.TestScript) &&
                                        !StepClassificationHelper.IsAuxiliaryStep(r.TestSteps ?? string.Empty));
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"IsFullyLockedAsync: Failed to get run results for TestCaseId={testCaseId}, SuiteId={suiteId}: {ex.Message}");
                }

                if (actualTestStepCount == 0)
                {
                    actualTestStepCount = lockRecords.Count(r =>
                        !string.IsNullOrEmpty(r.TestSteps) &&
                        !StepClassificationHelper.IsAuxiliaryStep(r.TestSteps));
                }

                return actualTestStepCount > 0 && lockedStepCount >= actualTestStepCount;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"IsFullyLockedAsync: Failed for TestCaseId={testCaseId}, SuiteId={suiteId}: {ex.Message}", ex);
                return false;
            }
        }

        public async Task<string> GetLockedStepScriptAsync(long testCaseId, int stepNo, long suiteId = 0)
        {
            try
            {
                var lockRecords = await _lockTestCaseQueryService.GetList(
                    new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });
                var matchedRecord = lockRecords.FirstOrDefault(l => l.IsStepLock && l.StepNo == stepNo);
                return matchedRecord?.GenPhase_TestScript;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"GetLockedStepScriptAsync: Failed for TestCaseId={testCaseId}, StepNo={stepNo}, SuiteId={suiteId}: {ex.Message}", ex);
                return null;
            }
        }

        public async Task<TData<List<LockTestCaseQueryEntity>>> GetLockedStepsAsync(long testCaseId, long suiteId = 0)
        {
            var result = new TData<List<LockTestCaseQueryEntity>>();
            try
            {
                var lockRecords = await _lockTestCaseQueryService.GetList(
                    new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });
                result.Data = lockRecords;
                result.Total = lockRecords.Count;
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
            }
            return result;
        }
    }
}
