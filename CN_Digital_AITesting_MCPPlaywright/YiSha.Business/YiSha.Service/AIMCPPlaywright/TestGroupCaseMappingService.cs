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
    /// 日 期：2026-03-20 09:13
    /// 描 述：服务类
    /// </summary>
    public class TestGroupCaseMappingService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<TestGroupCaseMappingEntity>> GetList(TestGroupCaseMappingListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<TestGroupCaseMappingEntity>> GetPageList(TestGroupCaseMappingListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TestGroupCaseMappingEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestGroupCaseMappingEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(TestGroupCaseMappingEntity entity)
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
            await this.BaseRepository().Delete<TestGroupCaseMappingEntity>(idArr);
        }

        public async Task DeleteByTestGroupId(long testGroupId)
        {
            var expression = LinqExtensions.True<TestGroupCaseMappingEntity>();
            expression = expression.And(t => t.TestGroupId == testGroupId);
            await this.BaseRepository().Delete(expression);
        }
        #endregion

        #region 私有方法
        private Expression<Func<TestGroupCaseMappingEntity, bool>> ListFilter(TestGroupCaseMappingListParam param)
        {
            var expression = LinqExtensions.True<TestGroupCaseMappingEntity>();
            if (param != null)
            {
                if (param.TestGroupId.HasValue)
                {
                    expression = expression.And(t => t.TestGroupId == param.TestGroupId.Value);
                }
                if (param.TestcaseId.HasValue)
                {
                    expression = expression.And(t => t.TestcaseId == param.TestcaseId.Value);
                }
                if (param.Status.HasValue)
                {
                    expression = expression.And(t => t.Status == param.Status.Value);
                }
                if (param.TestGroupIdList != null && param.TestGroupIdList.Count > 0)
                {
                    expression = expression.And(t => param.TestGroupIdList.Contains(t.TestGroupId));
                }
            }
            return expression;
        }
        #endregion
    }
}
