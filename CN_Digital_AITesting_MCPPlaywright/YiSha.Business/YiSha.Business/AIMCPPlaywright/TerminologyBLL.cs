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
    /// 日 期：2025-11-13 16:52
    /// 描 述：业务类
    /// </summary>
    public class TerminologyBLL
    {
        private TerminologyService terminologyService = new TerminologyService();

        #region 获取数据
        public async Task<TData<List<TerminologyEntity>>> GetList(TerminologyListParam param)
        {
            TData<List<TerminologyEntity>> obj = new TData<List<TerminologyEntity>>();
            obj.Data = await terminologyService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<TerminologyEntity>>> GetPageList(TerminologyListParam param, Pagination pagination)
        {
            TData<List<TerminologyEntity>> obj = new TData<List<TerminologyEntity>>();
            obj.Data = await terminologyService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<TerminologyEntity>> GetEntity(long id)
        {
            TData<TerminologyEntity> obj = new TData<TerminologyEntity>();
            obj.Data = await terminologyService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(TerminologyEntity entity)
        {
            TData<string> obj = new TData<string>();
            await terminologyService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await terminologyService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
