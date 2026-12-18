using System;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    public class LockTestCaseQueryBLL
    {
        private readonly LockTestCaseQueryService lockTestCaseQueryService = new LockTestCaseQueryService();
        private readonly ILockStatusProvider _lockStatusProvider;
        private readonly IStepLockProcessor _stepLockProcessor;
        private readonly IBatchLockProcessor _batchLockProcessor;

        public LockTestCaseQueryBLL() { }

        public LockTestCaseQueryBLL(
            ILockStatusProvider lockStatusProvider,
            IStepLockProcessor stepLockProcessor,
            IBatchLockProcessor batchLockProcessor)
        {
            _lockStatusProvider = lockStatusProvider;
            _stepLockProcessor = stepLockProcessor;
            _batchLockProcessor = batchLockProcessor;
        }

        #region 获取数据
        public async Task<TData<List<LockTestCaseQueryEntity>>> GetList(LockTestCaseQueryListParam param)
        {
            TData<List<LockTestCaseQueryEntity>> obj = new TData<List<LockTestCaseQueryEntity>>();
            obj.Data = await lockTestCaseQueryService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<LockTestCaseQueryEntity>>> GetPageList(LockTestCaseQueryListParam param, Pagination pagination)
        {
            TData<List<LockTestCaseQueryEntity>> obj = new TData<List<LockTestCaseQueryEntity>>();
            obj.Data = await lockTestCaseQueryService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<LockTestCaseQueryEntity>> GetEntity(long id)
        {
            TData<LockTestCaseQueryEntity> obj = new TData<LockTestCaseQueryEntity>();
            obj.Data = await lockTestCaseQueryService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<TData> DeleteLockedQuery(long TestCaseId, string environmentId, long suiteId = 0)
        {
            var obj = await lockTestCaseQueryService.DeleteLockedQuery(TestCaseId, environmentId, suiteId);
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(LockTestCaseQueryEntity entity)
        {
            TData<string> obj = new TData<string>();
            await lockTestCaseQueryService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await lockTestCaseQueryService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteByTestCaseId(long testCaseId)
        {
            TData obj = new TData();
            var allRecords = await lockTestCaseQueryService.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId });
            foreach (var record in allRecords)
            {
                await lockTestCaseQueryService.DeleteForm(record.Id.ToString());
            }
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region Lock Logic (Delegated to Processors)

        public async Task ConsolidateLockQueryStatusAsync(long testCaseId, bool? targetState = null, long suiteId = 0)
        {
            if (_batchLockProcessor != null)
            {
                await _batchLockProcessor.ConsolidateAsync(testCaseId, targetState, suiteId);
            }
            else
            {
                var processor = new BatchLockProcessor();
                await processor.ConsolidateAsync(testCaseId, targetState, suiteId);
            }
        }

        public async Task<TData<CascadeUnlockResult>> CascadeUnlockStepsAsync(long testCaseId, int fromStepNo)
        {
            if (_stepLockProcessor != null)
            {
                return await _stepLockProcessor.CascadeUnlockAsync(testCaseId, fromStepNo);
            }
            var processor = new StepLockProcessor(new BatchLockProcessor());
            return await processor.CascadeUnlockAsync(testCaseId, fromStepNo);
        }

        public async Task<TData<StepLockStatusResult>> GetStepLockStatusAsync(long testCaseId, long suiteId = 0)
        {
            if (_lockStatusProvider != null)
            {
                return await _lockStatusProvider.GetStepLockStatusAsync(testCaseId, suiteId);
            }
            var provider = new LockStatusProvider(new TestCaseBLL(), new TestCaseRunResultBLL());
            return await provider.GetStepLockStatusAsync(testCaseId, suiteId);
        }

        public async Task<TData<SelectiveUnlockResult>> SelectiveUnlockStepsAsync(long testCaseId, List<int> stepNos)
        {
            if (_stepLockProcessor != null)
            {
                return await _stepLockProcessor.SelectiveUnlockAsync(testCaseId, stepNos);
            }
            var processor = new StepLockProcessor(new BatchLockProcessor());
            return await processor.SelectiveUnlockAsync(testCaseId, stepNos);
        }

        public async Task SelectiveUnlockByStepNosAsync(long testCaseId, List<int> stepNos, string trigger, LockClearingPolicyEnum policy)
        {
            if (_stepLockProcessor != null)
            {
                await _stepLockProcessor.SelectiveUnlockByStepNosAsync(testCaseId, stepNos, trigger, policy);
                return;
            }
            var processor = new StepLockProcessor(new BatchLockProcessor());
            await processor.SelectiveUnlockByStepNosAsync(testCaseId, stepNos, trigger, policy);
        }

        public async Task<TData> FullUnlockByTestCaseIdAsync(long testCaseId)
        {
            if (_batchLockProcessor != null)
            {
                return await _batchLockProcessor.UnlockAllAsync(testCaseId, string.Empty);
            }
            var processor = new BatchLockProcessor();
            return await processor.UnlockAllAsync(testCaseId, string.Empty);
        }

        #endregion
    }
}
