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
    /// 日 期：2025-05-22 09:54
    /// 描 述：业务类
    /// </summary>
    public class AIWorkFlowBLL
    {
        private AIWorkFlowService aIWorkFlowService = new AIWorkFlowService();

        #region 获取数据
        public async Task<TData<List<AIWorkFlowEntity>>> GetList(AIWorkFlowListParam param)
        {
            TData<List<AIWorkFlowEntity>> obj = new TData<List<AIWorkFlowEntity>>();
            obj.Data = await aIWorkFlowService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<AIWorkFlowEntity>>> GetPageList(AIWorkFlowListParam param, Pagination pagination)
        {
            TData<List<AIWorkFlowEntity>> obj = new TData<List<AIWorkFlowEntity>>();
            obj.Data = await aIWorkFlowService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<AIWorkFlowEntity>> GetEntity(long id)
        {
            TData<AIWorkFlowEntity> obj = new TData<AIWorkFlowEntity>();
            obj.Data = await aIWorkFlowService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(AIWorkFlowEntity entity)
        {
            TData<string> obj = new TData<string>();
            await aIWorkFlowService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await aIWorkFlowService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
