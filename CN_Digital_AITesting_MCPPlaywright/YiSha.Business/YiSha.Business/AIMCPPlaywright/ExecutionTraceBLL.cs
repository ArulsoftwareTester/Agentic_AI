using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    public class ExecutionTraceBLL
    {
        private ExecutionTraceService _executionTraceService = new ExecutionTraceService();

        #region Get Data
        public async Task<TData<List<ExecutionTraceEntity>>> GetList(ExecutionTraceListParam param)
        {
            TData<List<ExecutionTraceEntity>> obj = new TData<List<ExecutionTraceEntity>>();
            obj.Data = await _executionTraceService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<ExecutionTraceEntity>> GetEntity(long id)
        {
            TData<ExecutionTraceEntity> obj = new TData<ExecutionTraceEntity>();
            obj.Data = await _executionTraceService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<TData<List<ExecutionTraceEntity>>> GetByRunGuidAsync(string runGuid)
        {
            TData<List<ExecutionTraceEntity>> obj = new TData<List<ExecutionTraceEntity>>();
            obj.Data = await _executionTraceService.GetByRunGuid(runGuid);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public virtual async Task<TData<ExecutionTraceEntity>> GetLastFailureTraceAsync(long testCaseId, long suiteId)
        {
            TData<ExecutionTraceEntity> obj = new TData<ExecutionTraceEntity>();
            obj.Data = await _executionTraceService.GetLastFailureTrace(testCaseId, suiteId);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<TData<List<ExecutionTraceEntity>>> GetByRunBatchGuidAsync(string runBatchGuid)
        {
            TData<List<ExecutionTraceEntity>> obj = new TData<List<ExecutionTraceEntity>>();
            obj.Data = await _executionTraceService.GetByRunBatchGuid(runBatchGuid);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region Submit Data
        public async Task<TData<string>> SaveForm(ExecutionTraceEntity entity)
        {
            TData<string> obj = new TData<string>();
            await _executionTraceService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public virtual async Task<TData<string>> WriteTraceAsync(
            string runGuid,
            long suiteId,
            long testCaseId,
            string phase,
            string status,
            DateTime? startTime = null,
            DateTime? endTime = null,
            string inputSnapshot = null,
            string outputSnapshot = null,
            string errorMessage = null,
            string suggestion = null,
            long? parentTraceId = null)
        {
            TData<string> obj = new TData<string>();
            var entity = new ExecutionTraceEntity
            {
                RunGuid = runGuid,
                SuiteId = suiteId,
                TestCaseId = testCaseId,
                Phase = phase,
                Status = status,
                StartTime = startTime,
                EndTime = endTime,
                DurationMs = startTime.HasValue && endTime.HasValue
                    ? (int)(endTime.Value - startTime.Value).TotalMilliseconds
                    : null,
                InputSnapshot = inputSnapshot,
                OutputSnapshot = outputSnapshot,
                ErrorMessage = errorMessage,
                Suggestion = suggestion,
                ParentTraceId = parentTraceId
            };
            await _executionTraceService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await _executionTraceService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteByTestCaseAndSuiteAsync(long testCaseId, long suiteId)
        {
            TData obj = new TData();
            await _executionTraceService.DeleteByTestCaseAndSuiteAsync(testCaseId, suiteId);
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// P-Fix-TraceCleanupByRunGuid: soft-delete all traces under one RunGuid.
        /// Immune to SuiteId drift on historical orphan rows (SuiteId=0).
        /// </summary>
        public async Task<TData> DeleteByRunGuidAsync(string runGuid)
        {
            TData obj = new TData();
            await _executionTraceService.DeleteByRunGuidAsync(runGuid);
            obj.Tag = 1;
            return obj;
        }
        #endregion
    }
}
