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
    /// 日 期：2025-06-10 17:06
    /// 描 述：业务类
    /// </summary>
    public class SuitTestCaseMapBLL
    {
        private SuitTestCaseMapService suitTestCaseMapService = new SuitTestCaseMapService();

        #region 获取数据
        public async Task<TData<List<SuitTestCaseMapEntity>>> GetList(SuitTestCaseMapListParam param)
        {
            TData<List<SuitTestCaseMapEntity>> obj = new TData<List<SuitTestCaseMapEntity>>();
            obj.Data = await suitTestCaseMapService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<SuitTestCaseMapEntity>>> GetPageList(SuitTestCaseMapListParam param, Pagination pagination)
        {
            TData<List<SuitTestCaseMapEntity>> obj = new TData<List<SuitTestCaseMapEntity>>();
            obj.Data = await suitTestCaseMapService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<SuitTestCaseMapEntity>> GetEntity(long id)
        {
            TData<SuitTestCaseMapEntity> obj = new TData<SuitTestCaseMapEntity>();
            obj.Data = await suitTestCaseMapService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(SuitTestCaseMapEntity entity)
        {
            TData<string> obj = new TData<string>();
            await suitTestCaseMapService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await suitTestCaseMapService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
