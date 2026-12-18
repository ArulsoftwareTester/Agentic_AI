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
    /// 日 期：2026-01-29 16:13
    /// 描 述：服务类
    /// </summary>
    public class TestingPhaseService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<TestingPhaseEntity>> GetList(TestingPhaseListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<TestingPhaseEntity>> GetPageList(TestingPhaseListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TestingPhaseEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestingPhaseEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(TestingPhaseEntity entity)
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
            await this.BaseRepository().Delete<TestingPhaseEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<TestingPhaseEntity, bool>> ListFilter(TestingPhaseListParam param)
        {
            var expression = LinqExtensions.True<TestingPhaseEntity>();
            if (param != null)
            {
                if (param.ProjectId > 0)
                {
                    expression = expression.And(t => t.ProjectId == param.ProjectId);
                }
            }
            return expression;
        }
        #endregion
    }
}
