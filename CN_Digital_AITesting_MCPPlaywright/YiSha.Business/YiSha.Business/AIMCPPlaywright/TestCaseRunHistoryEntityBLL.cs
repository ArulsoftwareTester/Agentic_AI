using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-08-19 15:14
    /// 描 述：业务类
    /// </summary>
    public class TestCaseRunHistoryEntityBLL
    {
        private TestCaseRunHistoryEntityService testCaseRunHistoryEntityService = new TestCaseRunHistoryEntityService();

        #region 获取数据
        public async Task<TData<TestCaseRunHistoryEntity>> GetNeedToRunTestCase(long testCaseId)
        {
            TData<TestCaseRunHistoryEntity> obj = new TData<TestCaseRunHistoryEntity>();
            obj.Data = await testCaseRunHistoryEntityService.GetNeedToRunTestCase(testCaseId);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        public async Task<TData<TestCaseRunHistoryEntity>> GetNeedToRunTestCase(ScreenNameEnum runType, long? projectId)
        {
            TData<TestCaseRunHistoryEntity> obj = new TData<TestCaseRunHistoryEntity>();
            obj.Data = await testCaseRunHistoryEntityService.GetNeedToRunTestCase(runType, projectId);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public virtual async Task<TData<List<TestCaseRunHistoryEntity>>> GetList(TestCaseRunHistoryParam param)
        {
            TData<List<TestCaseRunHistoryEntity>> obj = new TData<List<TestCaseRunHistoryEntity>>();
            obj.Data = await testCaseRunHistoryEntityService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// P1-Fix-SlowAutoJobSql: Lightweight projection query for AutoJob concurrency check.
        /// Returns only lightweight fields needed by PostTestCaseToAIAgentJob —
        /// explicitly skips ActualResult/TestStepComplete/IssueSummary large columns
        /// that caused 18s+ SQL on Azure SQL and exhausted the ADO.NET connection pool.
        ///
        /// Caller pattern:
        ///   var list = await bll.GetRunningLightListByProjectAsync(projectId, statuses);
        ///   int active = list.Count(r => r.StartRunTime == null ||
        ///                                r.StartRunTime.Value.AddMinutes(30) >= DateTime.Now);
        ///
        /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md P1 Slow AutoJob SQL.
        /// </summary>
        public virtual async Task<List<TestCaseRunHistoryEntity>> GetRunningLightListByProjectAsync(
            long? projectId,
            List<TestCaseRunStatus> runningStatuses)
        {
            return await testCaseRunHistoryEntityService.GetRunningLightListByProjectAsync(projectId, runningStatuses);
        }

        /// <summary>
        /// P-Fix-LiveBatchSweep: Lightweight projection query by RunBatchGuid list.
        /// See TestCaseRunHistoryEntityService.GetLightListByBatchGuidsAsync for details.
        /// </summary>
        public virtual async Task<List<TestCaseRunHistoryEntity>> GetLightListByBatchGuidsAsync(List<string> runBatchGuids)
        {
            return await testCaseRunHistoryEntityService.GetLightListByBatchGuidsAsync(runBatchGuids);
        }
        /// <summary>
        /// 
        /// </summary>
        /// <param name="id">id</param>
        /// <returns></returns>
        public async Task<TData<TestCaseRunHistoryEntity>> GetEntity(long id)
        {
            TData<TestCaseRunHistoryEntity> obj = new();
            obj.Data = await testCaseRunHistoryEntityService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        /// <summary>
        /// 
        /// 
        /// <param name="id"></param>
        /// <param name="environmentId">环境ID</param>
        /// <param name="suiteId">套件ID，可选，不为0时过滤结果</param>
        /// <returns></returns>
        public async Task<TData<TestCaseRunHistoryEntity>> GetEntity(long id, long environmentId, long suiteId = 0)
        {
            TData<TestCaseRunHistoryEntity> obj = new();
            obj.Data = await testCaseRunHistoryEntityService.GetEntity(id, environmentId, suiteId);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        /// <summary>
        /// P0-Perf-LockTestCaseQuery: Lock 门禁轻量查询（不含 ActualResult/TestStepComplete）。
        /// Tier A: 强制 SuiteId 三元组门禁。
        /// </summary>
        public async Task<TData<TestCaseRunHistoryEntity>> GetLatestForLockGateAsync(long testCaseId, long environmentId, long suiteId)
        {
            TData<TestCaseRunHistoryEntity> obj = new();
            obj.Data = await testCaseRunHistoryEntityService.GetLatestForLockGateAsync(testCaseId, environmentId, suiteId);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        public virtual async Task<TData<TestCaseRunHistoryEntity>> GetEntityByRunGuid(string runGuid)
        {
            TData<TestCaseRunHistoryEntity> obj = new();
            obj.Data = await testCaseRunHistoryEntityService.GetEntityByRunGuid(runGuid);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public virtual async Task<TData<TestCaseRunHistoryEntity>> GetLatestByTestCaseId(long testCaseId)
        {
            TData<TestCaseRunHistoryEntity> obj = new();
            obj.Data = await testCaseRunHistoryEntityService.GetLatestByTestCaseId(testCaseId);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<TData<List<TestCaseRunHistoryEntity>>> GetPageList(TestCaseRunHistoryParam param, Pagination pagination)
        {
            TData<List<TestCaseRunHistoryEntity>> obj = new TData<List<TestCaseRunHistoryEntity>>();
            obj.Data = await testCaseRunHistoryEntityService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 提交数据

        public virtual async Task<TData<string>> SaveForm(TestCaseRunHistoryEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testCaseRunHistoryEntityService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task SaveForm(List<TestCaseRunHistoryEntity> entitys)
        {
            await testCaseRunHistoryEntityService.SaveForm(entitys);
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 3
        /// Update only LastStepTime field (per-step heartbeat). Avoids full SaveForm
        /// to minimize DB round-trips during step loop.
        /// Called by OrchestratorStepExecutor before each step execution.
        /// </summary>
        public async Task UpdateLastStepTimeAsync(string runGuid, DateTime stepTime)
        {
            if (string.IsNullOrEmpty(runGuid)) return;
            try
            {
                await testCaseRunHistoryEntityService.UpdateLastStepTimeAsync(runGuid, stepTime);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[RunHistoryBLL] UpdateLastStepTimeAsync failed (runGuid={runGuid}): {ex.Message}");
            }
        }

        public async Task UpdateIsLockQueryByTestCaseIdAsync(long testCaseId, bool isLockQuery)
        {
            await testCaseRunHistoryEntityService.UpdateIsLockQueryByTestCaseIdAsync(testCaseId, isLockQuery);
        }

        public async Task UpdateIsLockQueryBySuiteAsync(long testCaseId, long suiteId, bool isLockQuery)
        {
            await testCaseRunHistoryEntityService.UpdateIsLockQueryBySuiteAsync(testCaseId, suiteId, isLockQuery);
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testCaseRunHistoryEntityService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
