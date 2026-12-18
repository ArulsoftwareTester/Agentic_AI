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
    /// 日 期：2025-10-22 14:23
    /// 描 述：业务类
    /// </summary>
    public class BreakingChangeAndTestCaseMappingBLL
    {
        private BreakingChangeAndTestCaseMappingService breakingChangeAndTestCaseMappingService = new BreakingChangeAndTestCaseMappingService();

        #region 获取数据
        public async Task<TData<List<BreakingChangeAndTestCaseMappingEntity>>> GetList(BreakingChangeAndTestCaseMappingListParam param)
        {
            TData<List<BreakingChangeAndTestCaseMappingEntity>> obj = new TData<List<BreakingChangeAndTestCaseMappingEntity>>();
            obj.Data = await breakingChangeAndTestCaseMappingService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<BreakingChangeAndTestCaseMappingEntity>>> GetPageList(BreakingChangeAndTestCaseMappingListParam param, Pagination pagination)
        {
            TData<List<BreakingChangeAndTestCaseMappingEntity>> obj = new TData<List<BreakingChangeAndTestCaseMappingEntity>>();
            obj.Data = await breakingChangeAndTestCaseMappingService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<BreakingChangeAndTestCaseMappingEntity>> GetEntity(long id)
        {
            TData<BreakingChangeAndTestCaseMappingEntity> obj = new TData<BreakingChangeAndTestCaseMappingEntity>();
            obj.Data = await breakingChangeAndTestCaseMappingService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(BreakingChangeAndTestCaseMappingEntity entity)
        {
            TData<string> obj = new TData<string>();
            await breakingChangeAndTestCaseMappingService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }
        public async Task<TData<List<BreakingChangeAndTestCaseMappingEntity>>> SaveForm(List<BreakingChangeAndTestCaseMappingEntity> entitys)
        {
            TData<List<BreakingChangeAndTestCaseMappingEntity>> obj = new TData<List<BreakingChangeAndTestCaseMappingEntity>>();
            await breakingChangeAndTestCaseMappingService.SaveForm(entitys);
            obj.Data = entitys;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await breakingChangeAndTestCaseMappingService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
