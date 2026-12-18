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
    /// 日 期：2025-10-22 14:23
    /// 描 述：服务类
    /// </summary>
    public class BreakingChangeAndTestCaseMappingService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<BreakingChangeAndTestCaseMappingEntity>> GetList(BreakingChangeAndTestCaseMappingListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<BreakingChangeAndTestCaseMappingEntity>> GetPageList(BreakingChangeAndTestCaseMappingListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<BreakingChangeAndTestCaseMappingEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<BreakingChangeAndTestCaseMappingEntity>(id);
        }
        /// <summary>
        /// 根据BreakingChange查询到关联的TestCase ID列表
        /// </summary>
        /// <param name="param"></param>
        /// <returns></returns>
        public async Task<List<long>> GetTestCaseIdListByBreakingChange(BreakingChangeEntity breakingChangeEntity)
        {
            var expression = LinqExtensions.True<BreakingChangeAndTestCaseMappingEntity>();
            expression = expression.And(t => t.BaseIsDelete == 0 && t.BreakingChangeID == breakingChangeEntity.Id);
            //查询出所有需要删除的ID列表
            long[] idList = [.. this.BaseRepository().IQueryable(expression).Select(s => s.TestCaseID)];
            return [.. idList];
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(BreakingChangeAndTestCaseMappingEntity entity)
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
        public async Task SaveForm(List<BreakingChangeAndTestCaseMappingEntity> entitys)
        {
            entitys.ForEach(async item => { await item.Create(); });
            await this.BaseRepository().Insert(entitys);
        }

        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<BreakingChangeAndTestCaseMappingEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<BreakingChangeAndTestCaseMappingEntity, bool>> ListFilter(BreakingChangeAndTestCaseMappingListParam param)
        {
            var expression = LinqExtensions.True<BreakingChangeAndTestCaseMappingEntity>();
            if (param != null)
            {
                if (!param.BreakingChangeID.IsEmpty() && param.BreakingChangeID > 0)
                {
                    expression = expression.And(t => t.BreakingChangeID == param.BreakingChangeID);
                }
                if (!param.TestCaseID.IsEmpty() && param.TestCaseID > 0)
                {
                    expression = expression.And(t => param.TestCaseID == t.TestCaseID);
                }
                if (!param.Type.IsEmpty())
                {
                    expression = expression.And(t => (int)t.Type == int.Parse(param.Type));
                }
                if (!param.Status.IsEmpty())
                {
                    expression = expression.And(t => t.Status == int.Parse(param.Status));
                }
                if (param.TestCaseIdList != null && param.TestCaseIdList.Any())
                {
                    var testCaseIdSet = new HashSet<long>(
                        param.TestCaseIdList.Select(id => id.ParseToLong()).Distinct()
                    );
                    expression = expression.And(t => testCaseIdSet.Contains(t.TestCaseID));
                }
            }
            return expression;
        }
        #endregion
    }
}
