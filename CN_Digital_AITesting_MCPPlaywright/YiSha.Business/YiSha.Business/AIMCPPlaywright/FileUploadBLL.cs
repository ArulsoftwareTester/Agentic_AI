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
    /// 日 期：2025-05-09 13:56
    /// 描 述：业务类
    /// </summary>
    public class FileUploadBLL
    {
        private FileUploadService fileUploadService = new FileUploadService();

        #region 获取数据
        public async Task<TData<List<FileUploadEntity>>> GetList(FileUploadListParam param)
        {
            TData<List<FileUploadEntity>> obj = new TData<List<FileUploadEntity>>();
            obj.Data = await fileUploadService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<FileUploadEntity>>> GetPageList(FileUploadListParam param, Pagination pagination)
        {
            TData<List<FileUploadEntity>> obj = new TData<List<FileUploadEntity>>();
            obj.Data = await fileUploadService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<FileUploadEntity>> GetEntity(long id)
        {
            TData<FileUploadEntity> obj = new TData<FileUploadEntity>();
            obj.Data = await fileUploadService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(FileUploadEntity entity)
        {
            TData<string> obj = new TData<string>();
            await fileUploadService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await fileUploadService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
