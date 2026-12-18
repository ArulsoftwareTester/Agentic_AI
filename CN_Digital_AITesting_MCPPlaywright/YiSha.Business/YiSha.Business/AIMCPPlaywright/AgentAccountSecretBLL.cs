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
    /// 日 期：2025-11-11 15:10
    /// 描 述：平台账号信息业务类
    /// </summary>
    public class AgentAccountSecretBLL
    {
        private AgentAccountSecretService agentAccountSecretService = new AgentAccountSecretService();

        #region 获取数据
        public async Task<TData<List<AgentAccountSecretEntity>>> GetList(AgentAccountSecretListParam param)
        {
            TData<List<AgentAccountSecretEntity>> obj = new TData<List<AgentAccountSecretEntity>>();
            obj.Data = await agentAccountSecretService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<AgentAccountSecretEntity>>> GetPageList(AgentAccountSecretListParam param, Pagination pagination)
        {
            TData<List<AgentAccountSecretEntity>> obj = new TData<List<AgentAccountSecretEntity>>();
            obj.Data = await agentAccountSecretService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<AgentAccountSecretEntity>> GetEntity(long id)
        {
            TData<AgentAccountSecretEntity> obj = new TData<AgentAccountSecretEntity>();
            obj.Data = await agentAccountSecretService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(AgentAccountSecretEntity entity)
        {
            TData<string> obj = new TData<string>();
            await agentAccountSecretService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await agentAccountSecretService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
