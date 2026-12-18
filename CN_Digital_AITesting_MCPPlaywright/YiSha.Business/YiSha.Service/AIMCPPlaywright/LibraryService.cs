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
    /// 日 期：2025-05-12 10:24
    /// 描 述：服务类
    /// </summary>
    public class LibraryService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<LibraryEntity>> GetList(LibraryListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<LibraryEntity>> GetPageList(LibraryListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<LibraryEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<LibraryEntity>(id);
        }

        public async Task<bool> ExistByName(long projectId, string name, long? excludeId = null)
        {
            var expression = LinqExtensions.True<LibraryEntity>();
            expression = expression.And(t => t.ProjectId == projectId);
            expression = expression.And(t => t.Name == name);
            if (excludeId.HasValue)
            {
                expression = expression.And(t => t.Id != excludeId);
            }
            var entity = await this.BaseRepository().FindEntity(expression);
            return entity != null;
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(LibraryEntity entity)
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
            await this.BaseRepository().Delete<LibraryEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<LibraryEntity, bool>> ListFilter(LibraryListParam param)
        {
            var expression = LinqExtensions.True<LibraryEntity>();
            if (param != null)
            {
                if (param.ProjectId != "")
                {
                    expression = expression.And(t => t.ProjectId == param.ProjectId.ParseToLong());
                }
                if (!string.IsNullOrEmpty(param.Name))
                {
                    expression = expression.And(t => t.Name==param.Name);
                }
            }
            return expression;
        }
        #endregion
    }
}
