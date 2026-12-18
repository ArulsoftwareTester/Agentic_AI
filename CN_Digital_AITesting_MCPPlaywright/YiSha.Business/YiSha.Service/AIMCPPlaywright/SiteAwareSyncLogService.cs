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
using Microsoft.IdentityModel.Tokens;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-11-11 15:13
    /// 描 述：SiteAware同步日志服务类
    /// </summary>
    public class SiteAwareSyncLogService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<SiteAwareSyncLogEntity>> GetList(SiteAwareSyncLogListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<SiteAwareSyncLogEntity>> GetPageList(SiteAwareSyncLogListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<SiteAwareSyncLogEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<SiteAwareSyncLogEntity>(id);
        }
        public async Task<int> GetTotal(SiteAwareSyncLogListParam param)
        {
            var expression = ListFilter(param);
            var result = this.BaseRepository().IQueryable(expression).Count();
            return result;
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(SiteAwareSyncLogEntity entity)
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
            await this.BaseRepository().Delete<SiteAwareSyncLogEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<SiteAwareSyncLogEntity, bool>> ListFilter(SiteAwareSyncLogListParam param)
        {
            var expression = LinqExtensions.True<SiteAwareSyncLogEntity>();
            if (param != null)
            {
                if (!param.ProjectId.IsNullOrZero())
                {
                    expression = expression.And(w => w.ProjectId == param.ProjectId);
                }
                //if (!param.EnvironmentId.IsNullOrZero())
                //{
                //    expression = expression.And(w => w.EnvironmentId == param.EnvironmentId);
                //}
                if (!param.SiteAwareRunStatus.IsNullOrZero())
                {
                    expression = expression.And(w => w.SiteAwareRunStatus == param.SiteAwareRunStatus);
                }
            }
            return expression;
        }
        #endregion
    }
}
