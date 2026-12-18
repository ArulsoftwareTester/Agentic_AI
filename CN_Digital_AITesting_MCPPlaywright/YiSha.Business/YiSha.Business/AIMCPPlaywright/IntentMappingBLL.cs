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
    /// 日 期：2026-03-26 10:29
    /// 描 述：业务类
    /// </summary>
    public class IntentMappingBLL
    {
        private IntentMappingService intentMappingService = new IntentMappingService();

        #region 获取数据
        public async Task<TData<List<IntentMappingEntity>>> GetList(IntentMappingListParam param)
        {
            TData<List<IntentMappingEntity>> obj = new TData<List<IntentMappingEntity>>();
            obj.Data = await intentMappingService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<IntentMappingEntity>>> GetListByIntentIds(List<long> intentIds)
        {
            TData<List<IntentMappingEntity>> obj = new TData<List<IntentMappingEntity>>();
            obj.Data = await intentMappingService.GetListByIntentIds(intentIds);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<IntentMappingEntity>>> GetPageList(IntentMappingListParam param, Pagination pagination)
        {
            TData<List<IntentMappingEntity>> obj = new TData<List<IntentMappingEntity>>();
            obj.Data = await intentMappingService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<IntentMappingEntity>> GetEntity(long id)
        {
            TData<IntentMappingEntity> obj = new TData<IntentMappingEntity>();
            obj.Data = await intentMappingService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(IntentMappingEntity entity)
        {
            TData<string> obj = new TData<string>();
            await intentMappingService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await intentMappingService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
