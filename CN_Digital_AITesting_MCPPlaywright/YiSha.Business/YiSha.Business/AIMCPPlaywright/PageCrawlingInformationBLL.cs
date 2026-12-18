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
    /// 日 期：2025-12-16 14:30
    /// 描 述：业务类
    /// </summary>
    public class PageCrawlingInformationBLL
    {
        private PageCrawlingInformationService pageCrawlingInformationService = new PageCrawlingInformationService();

        #region 获取数据
        public async Task<TData<List<PageCrawlingInformationEntity>>> GetList(PageCrawlingInformationListParam param)
        {
            TData<List<PageCrawlingInformationEntity>> obj = new TData<List<PageCrawlingInformationEntity>>();
            obj.Data = await pageCrawlingInformationService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<PageCrawlingInformationEntity>>> GetPageList(PageCrawlingInformationListParam param, Pagination pagination)
        {
            TData<List<PageCrawlingInformationEntity>> obj = new TData<List<PageCrawlingInformationEntity>>();
            obj.Data = await pageCrawlingInformationService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<PageCrawlingInformationEntity>> GetEntity(long id)
        {
            TData<PageCrawlingInformationEntity> obj = new TData<PageCrawlingInformationEntity>();
            obj.Data = await pageCrawlingInformationService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(PageCrawlingInformationEntity entity)
        {
            TData<string> obj = new TData<string>();
            await pageCrawlingInformationService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await pageCrawlingInformationService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteAll()
        {
            TData obj = new TData();
            await pageCrawlingInformationService.DeleteAll();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<bool>> ExistsByPageUrl(string pageUrl, string RoleId)
        {
            TData<bool> obj = new TData<bool>();
            obj.Data = await pageCrawlingInformationService.ExistsByPageUrl(pageUrl, RoleId);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
