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
    /// 日 期：2026-02-03 10:37
    /// 描 述：业务类
    /// </summary>
    public class BatchRunRelationShipBLL
    {
        private BatchRunRelationShipService batchRunRelationShipService = new BatchRunRelationShipService();

        #region 获取数据
        public async Task<TData<List<BatchRunRelationShipEntity>>> GetList(BatchRunRelationShipListParam param)
        {
            TData<List<BatchRunRelationShipEntity>> obj = new TData<List<BatchRunRelationShipEntity>>();
            obj.Data = await batchRunRelationShipService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<BatchRunRelationShipEntity>>> GetPageList(BatchRunRelationShipListParam param, Pagination pagination)
        {
            TData<List<BatchRunRelationShipEntity>> obj = new TData<List<BatchRunRelationShipEntity>>();
            obj.Data = await batchRunRelationShipService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<BatchRunRelationShipEntity>> GetEntity(long id)
        {
            TData<BatchRunRelationShipEntity> obj = new TData<BatchRunRelationShipEntity>();
            obj.Data = await batchRunRelationShipService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<BatchRunRelationShipEntity> GetEntityByBatchIdAndModule(long batchRunId, string module)
        {
            return await batchRunRelationShipService.GetEntityByBatchIdAndModule(batchRunId, module);
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(BatchRunRelationShipEntity entity)
        {
            TData<string> obj = new TData<string>();
            await batchRunRelationShipService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await batchRunRelationShipService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteByModule(string module, long batchId)
        {
            TData obj = new TData();
            await batchRunRelationShipService.DeleteByModule(module, batchId);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
