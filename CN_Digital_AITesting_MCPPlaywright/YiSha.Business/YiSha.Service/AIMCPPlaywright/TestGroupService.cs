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
    /// 日 期：2026-03-20 09:12
    /// 描 述：服务类
    /// </summary>
    public class TestGroupService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<TestGroupEntity>> GetList(TestGroupListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<TestGroupEntity>> GetPageList(TestGroupListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TestGroupEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestGroupEntity>(id);
        }

        public async Task<bool> ExistByName(long projectId, string groupname, long? excludeId = null)
        {
            var expression = LinqExtensions.True<TestGroupEntity>();
            expression = expression.And(t => t.ProjectId == projectId);
            expression = expression.And(t => t.Groupname == groupname);
            if (excludeId.HasValue)
            {
                expression = expression.And(t => t.Id != excludeId);
            }
            var entity = await this.BaseRepository().FindEntity(expression);
            return entity != null;
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(TestGroupEntity entity)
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
            await this.BaseRepository().Delete<TestGroupEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<TestGroupEntity, bool>> ListFilter(TestGroupListParam param)
        {
            var expression = LinqExtensions.True<TestGroupEntity>();
            if (param != null)
            {
                if (!string.IsNullOrEmpty(param.ProjectId))
                {
                    expression = expression.And(t => t.ProjectId == param.ProjectId.ParseToLong());
                }
                if (param.Status > 0)
                {
                    expression = expression.And(t => t.Status == param.Status);
                }
            }
            return expression;
        }
        #endregion
    }
}
