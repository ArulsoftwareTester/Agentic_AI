using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;  // P-Fix-UnlockCascadeCache: RouteCacheManager

namespace YiSha.Business.AIMCPPlaywright
{
    public class StepLockProcessor : IStepLockProcessor
    {
        private readonly IBatchLockProcessor _batchLockProcessor;
        private readonly LockTestCaseQueryService _lockTestCaseQueryService = new LockTestCaseQueryService();

        public StepLockProcessor(IBatchLockProcessor batchLockProcessor)
        {
            _batchLockProcessor = batchLockProcessor;
        }

        public async Task<TData> LockStepAsync(long testCaseId, int stepNo, LockTestCaseQueryEntity lockData)
        {
            var result = new TData();
            try
            {
                await _lockTestCaseQueryService.SaveForm(lockData);
                await _batchLockProcessor.ConsolidateAsync(testCaseId, null);
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
            }
            return result;
        }

        public async Task<TData> UnlockStepAsync(long testCaseId, int stepNo)
        {
            var result = new TData();
            try
            {
                var allLockRecords = await _lockTestCaseQueryService.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId });
                var toDelete = allLockRecords.Where(l => l.StepNo == stepNo).ToList();

                foreach (var record in toDelete)
                {
                    await _lockTestCaseQueryService.DeleteForm(record.Id.ToString());
                }

                await _batchLockProcessor.ConsolidateAsync(testCaseId, null);

                /* P-Fix-UnlockCascadeCache: single-step unlock still invalidates routing
                 * for this case — the unlocked step will be re-routed on next run. */
                var evicted = RouteCacheManager.ClearCacheByTestCase(testCaseId);
                LogHelper.Info($"[LockAudit] UnlockStepAsync cascade-clear route cache: TestCaseId={testCaseId}, StepNo={stepNo}, evicted={evicted}");

                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
            }
            return result;
        }

        public async Task<TData<CascadeUnlockResult>> CascadeUnlockAsync(long testCaseId, int fromStepNo)
        {
            var result = new TData<CascadeUnlockResult>();
            try
            {
                var allLockRecords = await _lockTestCaseQueryService.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId });
                var toDelete = allLockRecords.Where(l => l.StepNo >= fromStepNo).ToList();
                var unlockedStepNos = toDelete.Select(l => l.StepNo).OrderBy(n => n).ToList();

                foreach (var record in toDelete)
                {
                    await _lockTestCaseQueryService.DeleteForm(record.Id.ToString());
                }

                await _batchLockProcessor.ConsolidateAsync(testCaseId, null);

                /* P-Fix-UnlockCascadeCache: cascade unlock from step N invalidates routing
                 * for all steps N+ — they will be re-routed on next run. */
                var evicted = RouteCacheManager.ClearCacheByTestCase(testCaseId);
                LogHelper.Info($"[LockAudit] CascadeUnlockAsync cascade-clear route cache: TestCaseId={testCaseId}, FromStepNo={fromStepNo}, evicted={evicted}");

                result.Data = new CascadeUnlockResult
                {
                    UnlockedCount = toDelete.Count,
                    UnlockedStepNos = unlockedStepNos
                };
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
            }
            return result;
        }

        public async Task<TData<SelectiveUnlockResult>> SelectiveUnlockAsync(long testCaseId, List<int> stepNos)
        {
            var result = new TData<SelectiveUnlockResult>();
            try
            {
                if (stepNos == null || !stepNos.Any())
                {
                    result.Tag = 1;
                    result.Data = new SelectiveUnlockResult { UnlockedTestCaseCount = 0, UnlockedStepCount = 0, Details = new List<TestCaseUnlockDetail>() };
                    return result;
                }

                var allLockRecords = await _lockTestCaseQueryService.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId });
                var toDelete = allLockRecords.Where(l => l.IsStepLock && stepNos.Contains(l.StepNo)).ToList();
                var unlockedStepNos = toDelete.Select(l => l.StepNo).OrderBy(n => n).ToList();

                foreach (var record in toDelete)
                {
                    await _lockTestCaseQueryService.DeleteForm(record.Id.ToString());
                }

                await _batchLockProcessor.ConsolidateAsync(testCaseId, null);

                /* P-Fix-UnlockCascadeCache: selective unlock invalidates routing for
                 * the unlocked steps — they will be re-routed on next run. */
                var evicted = RouteCacheManager.ClearCacheByTestCase(testCaseId);
                LogHelper.Info($"[LockAudit] SelectiveUnlockAsync cascade-clear route cache: TestCaseId={testCaseId}, StepNos=[{string.Join(",", stepNos)}], evicted={evicted}");

                result.Data = new SelectiveUnlockResult
                {
                    UnlockedTestCaseCount = toDelete.Any() ? 1 : 0,
                    UnlockedStepCount = toDelete.Count,
                    Details = new List<TestCaseUnlockDetail>
                    {
                        new TestCaseUnlockDetail
                        {
                            TestCaseId = testCaseId,
                            UnlockedStepNos = unlockedStepNos
                        }
                    }
                };
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
            }
            return result;
        }

        public async Task SelectiveUnlockByStepNosAsync(long testCaseId, List<int> stepNos, string trigger, LockClearingPolicyEnum policy)
        {
            if (stepNos == null || !stepNos.Any())
                return;

            if (policy == LockClearingPolicyEnum.Protected)
            {
                LogHelper.Warn($"[LockAudit] Unlock blocked by Protected policy: TestCaseId={testCaseId}, Trigger={trigger}, StepNos={string.Join(",", stepNos)}");
                return;
            }

            var existingRecords = await _lockTestCaseQueryService.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId });
            if (existingRecords == null || !existingRecords.Any())
                return;

            var toDelete = existingRecords
                .Where(l => stepNos.Contains(l.StepNo))
                .ToList();

            foreach (var lockEntity in toDelete)
            {
                await _lockTestCaseQueryService.DeleteForm(lockEntity.Id.ToString());
                LogHelper.Info($"[LockAudit] Step unlocked: TestCaseId={testCaseId}, StepNo={lockEntity.StepNo}, Trigger={trigger}, Policy={policy}");
            }

            await _batchLockProcessor.ConsolidateAsync(testCaseId, null);
            LogHelper.Info($"[LockAudit] IsLockQuery consolidated after selective unlock: TestCaseId={testCaseId}, Trigger={trigger}");

            /* P-Fix-UnlockCascadeCache: selective unlock by stepNos (used by useStepEditor
             * save flow when steps are modified) also invalidates routing. */
            var evicted = RouteCacheManager.ClearCacheByTestCase(testCaseId);
            LogHelper.Info($"[LockAudit] SelectiveUnlockByStepNosAsync cascade-clear route cache: TestCaseId={testCaseId}, Trigger={trigger}, evicted={evicted}");
        }
    }
}
