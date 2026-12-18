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
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunHistory;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-01-29 16:13
    /// 描 述：业务类
    /// </summary>
    public class BatchRunBLL
    {
        private BatchRunService batchRunService = new BatchRunService();

        #region 获取数据
        public async Task<TData<List<BatchRunEntity>>> GetList(BatchRunListParam param)
        {
            TData<List<BatchRunEntity>> obj = new TData<List<BatchRunEntity>>();
            obj.Data = await batchRunService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<BatchRunEntity>>> GetPageList(BatchRunListParam param, Pagination pagination)
        {
            TData<List<BatchRunEntity>> obj = new TData<List<BatchRunEntity>>();
            obj.Data = await batchRunService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<BatchRunEntity>> GetEntity(long id)
        {
            TData<BatchRunEntity> obj = new TData<BatchRunEntity>();
            obj.Data = await batchRunService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<TData<List<TestCaseRunHistoryLockedOutput>>> GetTestCaseRunHistoryByBatch(string batchId, string environmentId)
        {
            TData<List<TestCaseRunHistoryLockedOutput>> obj = new TData<List<TestCaseRunHistoryLockedOutput>>();
            obj.Data = await batchRunService.GetTestCaseRunHistoryByBatch(batchId, environmentId);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(BatchRunEntity entity)
        {
            TData<string> obj = new TData<string>();
            await batchRunService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await batchRunService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
