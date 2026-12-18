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
    /// 日 期：2025-05-12 10:25
    /// 描 述：业务类
    /// </summary>
    public class SuiteBLL
    {
        private SuiteService suiteService = new SuiteService();

        #region 获取数据
        public async Task<TData<List<SuiteEntity>>> GetList(SuiteListParam param)
        {
            TData<List<SuiteEntity>> obj = new TData<List<SuiteEntity>>();
            obj.Data = await suiteService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<SuiteEntity>>> GetPageList(SuiteListParam param, Pagination pagination)
        {
            TData<List<SuiteEntity>> obj = new TData<List<SuiteEntity>>();
            obj.Data = await suiteService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<SuiteEntity>>> GetPageListForSuiteList(SuiteListParam param, Pagination pagination, bool includeTestCaseIds)
        {
            TData<List<SuiteEntity>> obj = new TData<List<SuiteEntity>>();
            obj.Data = await suiteService.GetPageListForSuiteList(param, pagination, includeTestCaseIds);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public virtual async Task<TData<SuiteEntity>> GetEntity(long id)
        {
            TData<SuiteEntity> obj = new TData<SuiteEntity>();
            obj.Data = await suiteService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(SuiteEntity entity)
        {
            TData<string> obj = new TData<string>();
            await suiteService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await suiteService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> UpdateDebugMode(long suiteId, byte debugMode)
        {
            TData obj = new TData();
            var entity = await suiteService.GetEntity(suiteId);
            if (entity != null)
            {
                entity.DebugMode = debugMode;
                await suiteService.SaveForm(entity);
                obj.Tag = 1;
                obj.Message = "设置DebugMode成功";
            }
            else
            {
                obj.Tag = 0;
                obj.Message = "Suite不存在";
            }
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
