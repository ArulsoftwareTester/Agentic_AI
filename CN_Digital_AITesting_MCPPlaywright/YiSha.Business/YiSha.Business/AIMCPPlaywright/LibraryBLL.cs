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
    /// 日 期：2025-05-12 10:24
    /// 描 述：业务类
    /// </summary>
    public class LibraryBLL
    {
        private LibraryService libraryService = new LibraryService();

        #region 获取数据
        public async Task<TData<List<LibraryEntity>>> GetList(LibraryListParam param)
        {
            TData<List<LibraryEntity>> obj = new TData<List<LibraryEntity>>();
            obj.Data = await libraryService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<LibraryEntity>>> GetPageList(LibraryListParam param, Pagination pagination)
        {
            TData<List<LibraryEntity>> obj = new TData<List<LibraryEntity>>();
            obj.Data = await libraryService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<LibraryEntity>> GetEntity(long id)
        {
            TData<LibraryEntity> obj = new TData<LibraryEntity>();
            obj.Data = await libraryService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        public async Task<bool> ExistByName(long projectId, string name, long? excludeId = null)
        {
            return await libraryService.ExistByName(projectId, name, excludeId);
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(LibraryEntity entity)
        {
            TData<string> obj = new TData<string>();
            await libraryService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await libraryService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
