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
    /// 日 期：2025-12-29 11:06
    /// 描 述：业务类
    /// </summary>
    public class CaseArchiveBLL
    {
        private CaseArchiveService caseArchiveService = new CaseArchiveService();

        #region 获取数据
        public async Task<TData<List<CaseArchiveEntity>>> GetList(CaseArchiveListParam param)
        {
            TData<List<CaseArchiveEntity>> obj = new TData<List<CaseArchiveEntity>>();
            obj.Data = await caseArchiveService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<CaseArchiveEntity>>> GetPageList(CaseArchiveListParam param, Pagination pagination)
        {
            TData<List<CaseArchiveEntity>> obj = new TData<List<CaseArchiveEntity>>();
            obj.Data = await caseArchiveService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<CaseArchiveEntity>> GetEntity(long id)
        {
            TData<CaseArchiveEntity> obj = new TData<CaseArchiveEntity>();
            obj.Data = await caseArchiveService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(CaseArchiveEntity entity)
        {
            TData<string> obj = new TData<string>();
            await caseArchiveService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await caseArchiveService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        public async Task<TData<List<string>>> GetDistinctModules(string projectId)
        {
            TData<List<string>> obj = new TData<List<string>>();
            obj.Data = await caseArchiveService.GetDistinctModules(projectId);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }
        #endregion
    }
}
