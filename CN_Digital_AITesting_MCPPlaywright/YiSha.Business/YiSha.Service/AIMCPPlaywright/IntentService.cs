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
    /// 日 期：2026-03-26 10:28
    /// 描 述：服务类
    /// </summary>
    public class IntentService :  RepositoryFactory
    {
        #region 获取数据
        public async Task<List<IntentEntity>> GetList(IntentListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<IntentEntity>> GetPageList(IntentListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list= await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<IntentEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<IntentEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(IntentEntity entity)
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
            await this.BaseRepository().Delete<IntentEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<IntentEntity, bool>> ListFilter(IntentListParam param)
        {
            var expression = LinqExtensions.True<IntentEntity>();
            if (param != null)
            {
                if (param.TestcaseId.HasValue)
                {
                    expression = expression.And(t => t.TestcaseId == param.TestcaseId.Value);
                }
                if (param.IntentIds != null && param.IntentIds.Any())
                {
                    var intentIdSet = new HashSet<long>(param.IntentIds);
                    expression = expression.And(t => intentIdSet.Contains(t.Id.Value));
                }
            }
            return expression;
        }
        #endregion
    }
}
