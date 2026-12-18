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
    /// 日 期：2025-12-29 12:03
    /// 描 述：业务类
    /// </summary>
    public class CaseTempBLL
    {
        private CaseTempService caseTempService = new CaseTempService();

        #region 获取数据
        public async Task<TData<List<CaseTempEntity>>> GetList(CaseTempListParam param)
        {
            TData<List<CaseTempEntity>> obj = new TData<List<CaseTempEntity>>();
            obj.Data = await caseTempService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<CaseTempEntity>>> GetPageList(CaseTempListParam param, Pagination pagination)
        {
            TData<List<CaseTempEntity>> obj = new TData<List<CaseTempEntity>>();
            obj.Data = await caseTempService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<CaseTempEntity>> GetEntity(long id)
        {
            TData<CaseTempEntity> obj = new TData<CaseTempEntity>();
            obj.Data = await caseTempService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(CaseTempEntity entity)
        {
            TData<string> obj = new TData<string>();
            await caseTempService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await caseTempService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
