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
    public class BreakingChangeImportHistoryBLL
    {
        private BreakingChangeImportHistoryService breakingChangeImportHistoryService = new BreakingChangeImportHistoryService();

        #region 获取数据
        public async Task<TData<List<BreakingChangeImportHistoryEntity>>> GetList(BreakingChangeImportHistoryListParam param)
        {
            TData<List<BreakingChangeImportHistoryEntity>> obj = new TData<List<BreakingChangeImportHistoryEntity>>();
            obj.Data = await breakingChangeImportHistoryService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<BreakingChangeImportHistoryEntity>>> GetPageList(BreakingChangeImportHistoryListParam param, Pagination pagination)
        {
            TData<List<BreakingChangeImportHistoryEntity>> obj = new TData<List<BreakingChangeImportHistoryEntity>>();
            obj.Data = await breakingChangeImportHistoryService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<BreakingChangeImportHistoryEntity>> GetEntity(long id)
        {
            TData<BreakingChangeImportHistoryEntity> obj = new TData<BreakingChangeImportHistoryEntity>();
            obj.Data = await breakingChangeImportHistoryService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(BreakingChangeImportHistoryEntity entity)
        {
            TData<string> obj = new TData<string>();
            await breakingChangeImportHistoryService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await breakingChangeImportHistoryService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
