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
    /// 日 期：2025-05-14 16:56
    /// 描 述：业务类
    /// </summary>
    public class MetaDataBLL
    {
        private MetaDataService metaDataService = new MetaDataService();

        #region 获取数据
        public async Task<TData<List<MetaDataEntity>>> GetList(MetaDataListParam param)
        {
            TData<List<MetaDataEntity>> obj = new TData<List<MetaDataEntity>>();
            obj.Data = await metaDataService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<MetaDataEntity>>> GetPageList(MetaDataListParam param, Pagination pagination)
        {
            TData<List<MetaDataEntity>> obj = new TData<List<MetaDataEntity>>();
            obj.Data = await metaDataService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<MetaDataEntity>> GetEntity(long id)
        {
            TData<MetaDataEntity> obj = new TData<MetaDataEntity>();
            obj.Data = await metaDataService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(MetaDataEntity entity)
        {
            TData<string> obj = new TData<string>();
            await metaDataService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await metaDataService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
