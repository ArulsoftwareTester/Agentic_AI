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
    /// 日 期：2025-07-07 15:39
    /// 描 述：业务类
    /// </summary>
    public class TermKnowledgeBLL
    {
        private TermKnowledgeService termKnowledgeService = new TermKnowledgeService();

        #region 获取数据
        public async Task<TData<List<TermKnowledgeEntity>>> GetList(TermKnowledgeListParam param)
        {
            TData<List<TermKnowledgeEntity>> obj = new TData<List<TermKnowledgeEntity>>();
            obj.Data = await termKnowledgeService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TermKnowledgeEntity>>> GetPageList(TermKnowledgeListParam param, Pagination pagination)
        {
            TData<List<TermKnowledgeEntity>> obj = new TData<List<TermKnowledgeEntity>>();
            obj.Data = await termKnowledgeService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TermKnowledgeEntity>> GetEntity(long id)
        {
            TData<TermKnowledgeEntity> obj = new TData<TermKnowledgeEntity>();
            obj.Data = await termKnowledgeService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TermKnowledgeEntity entity)
        {
            TData<string> obj = new TData<string>();
            await termKnowledgeService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await termKnowledgeService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
