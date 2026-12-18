using System;
using System.Linq;
using System.Text;
using System.Data.Common;
using System.Linq.Expressions;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-12-16 14:30
    /// 描 述：服务类
    /// </summary>
    public class PageCrawlingInformationService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<PageCrawlingInformationEntity>> GetList(PageCrawlingInformationListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<PageCrawlingInformationEntity>> GetPageList(PageCrawlingInformationListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<PageCrawlingInformationEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<PageCrawlingInformationEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(PageCrawlingInformationEntity entity)
        {
            if (entity.Id.IsNullOrZero())
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
            else
            {
                await entity.Modify();
                await this.BaseRepository().Update(entity);
            }
        }

        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<PageCrawlingInformationEntity>(idArr);
        }

        public async Task DeleteAll()
        {
            string sql = "DELETE FROM [dbo].[PageCrawlingInformationEntity]";
            await this.BaseRepository().ExecuteBySql(sql);
        }

        public async Task<bool> ExistsByPageUrl(string pageUrl, string RoleId)
        {
            var expression = LinqExtensions.True<PageCrawlingInformationEntity>();
            expression = expression.And(t => t.PageUrl.Contains(pageUrl) && t.RoleId.Contains(RoleId));
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList().Count > 0;
        }
        #endregion

        #region 私有方法
        private Expression<Func<PageCrawlingInformationEntity, bool>> ListFilter(PageCrawlingInformationListParam param)
        {
            var expression = LinqExtensions.True<PageCrawlingInformationEntity>();
            if (param != null)
            {
                if (param.ProjectId > 0)
                {
                    expression = expression.And(t => t.ProjectId == param.ProjectId);
                }
                if (!string.IsNullOrEmpty(param.PageName))
                {
                    expression = expression.And(t => t.PageName.Contains(param.PageName));
                }
                if (!string.IsNullOrEmpty(param.PageUrl))
                {
                    expression = expression.And(t => t.PageUrl.Contains(param.PageUrl));
                }
                if (!string.IsNullOrEmpty(param.PageLevel))
                {
                    expression = expression.And(t => t.PageLevel == param.PageLevel);
                }
                if (!string.IsNullOrEmpty(param.Host))
                {
                    expression = expression.And(t => t.PageUrl.Contains(param.Host));
                }
                if (!param.EnvironmentId.IsNullOrZero())
                {
                    expression = expression.And(t => t.EnvironmentId == param.EnvironmentId);
                }
                if (!string.IsNullOrEmpty(param.RoleId))
                {
                    expression = expression.And(t => t.RoleId == param.RoleId);
                }
            }
            return expression;
        }
        #endregion
    }
}
