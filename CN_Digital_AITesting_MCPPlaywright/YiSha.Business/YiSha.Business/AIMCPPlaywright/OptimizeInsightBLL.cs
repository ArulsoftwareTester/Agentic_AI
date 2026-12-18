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
    /// 日 期：2025-12-29 12:04
    /// 描 述：业务类
    /// </summary>
    public class OptimizeInsightBLL
    {
        private OptimizeInsightService optimizeInsightService = new OptimizeInsightService();

        #region 获取数据
        public async Task<TData<List<OptimizeInsightEntity>>> GetList(OptimizeInsightListParam param)
        {
            TData<List<OptimizeInsightEntity>> obj = new TData<List<OptimizeInsightEntity>>();
            obj.Data = await optimizeInsightService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<OptimizeInsightEntity>>> GetPageList(OptimizeInsightListParam param, Pagination pagination)
        {
            TData<List<OptimizeInsightEntity>> obj = new TData<List<OptimizeInsightEntity>>();
            obj.Data = await optimizeInsightService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<OptimizeInsightEntity>> GetEntity(long id)
        {
            TData<OptimizeInsightEntity> obj = new TData<OptimizeInsightEntity>();
            obj.Data = await optimizeInsightService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(OptimizeInsightEntity entity)
        {
            TData<string> obj = new TData<string>();
            await optimizeInsightService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await optimizeInsightService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
