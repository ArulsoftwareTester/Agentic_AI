using System;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-16 13:38
    /// 描 述：业务类
    /// </summary>
    public class TestCaseCurrentRunningBLL
    {
        private TestCaseCurrentRunningService testCaseCurrentRunningService = new TestCaseCurrentRunningService();

        #region 获取数据
        public virtual async Task<TData<List<TestCaseCurrentRunningEntity>>> GetList(TestCaseCurrentRunningListParam param)
        {
            TData<List<TestCaseCurrentRunningEntity>> obj = new TData<List<TestCaseCurrentRunningEntity>>();
            obj.Data = await testCaseCurrentRunningService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TestCaseCurrentRunningEntity>>> GetPageList(TestCaseCurrentRunningListParam param, Pagination pagination)
        {
            TData<List<TestCaseCurrentRunningEntity>> obj = new TData<List<TestCaseCurrentRunningEntity>>();
            obj.Data = await testCaseCurrentRunningService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TestCaseCurrentRunningEntity>> GetEntity(long id)
        {
            TData<TestCaseCurrentRunningEntity> obj = new TData<TestCaseCurrentRunningEntity>();
            obj.Data = await testCaseCurrentRunningService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public virtual async Task<TData<string>> SaveForm(TestCaseCurrentRunningEntity entity)
        {
            TData<string> obj = new TData<string>();
            await testCaseCurrentRunningService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await testCaseCurrentRunningService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        /// <summary>
        /// 
        /// </summary>
        /// <param name="testcaseId"></param>
        /// <param name="environmentId">环境ID</param>
        /// <returns></returns>
        public virtual async Task<TData> DeleteByTestCaseId(long testcaseId, string environmentId)
        {
            var obj = await testCaseCurrentRunningService.DeleteByTestCaseId(testcaseId, environmentId);
            return obj;
        }

        public async Task<bool> IsCurrentlyRunning(long testCaseId, long environmentId)
        {
            var param = new TestCaseCurrentRunningListParam
            {
                TestCaseId = testCaseId,
                EnvironmentId = environmentId
            };
            var list = await testCaseCurrentRunningService.GetList(param);
            return list != null && list.Any();
        }

        public async Task<bool> IsAnyCurrentlyRunning(List<long> testCaseIds, long environmentId)
        {
            if (testCaseIds == null || !testCaseIds.Any())
                return false;
            var param = new TestCaseCurrentRunningListParam
            {
                EnvironmentId = environmentId
            };
            var list = await testCaseCurrentRunningService.GetList(param);
            return list != null && list.Any(e => testCaseIds.Contains(e.TestCaseId));
        }

        /// <summary>
        /// P2.1 — 按 RunGuid 清理 TestCaseCurrentRunning 记录。
        ///
        /// close_browser 时 MCP 调用 /api/caserun/complete 通知 case 结束，
        /// 后端按 RunGuid 删除当前 running 记录。
        /// </summary>
        public virtual async Task<TData<int>> DeleteByRunGuid(string runGuid)
        {
            return await testCaseCurrentRunningService.DeleteByRunGuid(runGuid);
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
