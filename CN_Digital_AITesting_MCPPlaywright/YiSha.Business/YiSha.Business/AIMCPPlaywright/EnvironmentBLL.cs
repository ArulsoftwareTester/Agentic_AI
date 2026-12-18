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
    /// 日 期：2025-11-11 15:13
    /// 描 述：环境信息业务类
    /// </summary>
    public class EnvironmentBLL
    {
        private EnvironmentService environmentService = new EnvironmentService();

        #region 获取数据
        public async Task<TData<List<EnvironmentEntity>>> GetList(EnvironmentListParam param)
        {
            TData<List<EnvironmentEntity>> obj = new TData<List<EnvironmentEntity>>();
            obj.Data = await environmentService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<EnvironmentEntity>>> GetPageList(EnvironmentListParam param, Pagination pagination)
        {
            TData<List<EnvironmentEntity>> obj = new TData<List<EnvironmentEntity>>();
            obj.Data = await environmentService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<EnvironmentEntity>> GetEntity(long id)
        {
            TData<EnvironmentEntity> obj = new TData<EnvironmentEntity>();
            obj.Data = await environmentService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(EnvironmentEntity entity)
        {
            TData<string> obj = new TData<string>();
            await environmentService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await environmentService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
