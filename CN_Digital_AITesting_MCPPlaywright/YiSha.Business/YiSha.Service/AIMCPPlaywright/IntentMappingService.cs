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
    /// 日 期：2026-03-26 10:29
    /// 描 述：服务类
    /// </summary>
    public class IntentMappingService :  RepositoryFactory
    {
        #region 获取数据
        public async Task<List<IntentMappingEntity>> GetList(IntentMappingListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<IntentMappingEntity>> GetListByIntentIds(List<long> intentIds)
        {
            if (intentIds == null || !intentIds.Any())
            {
                return new List<IntentMappingEntity>();
            }
            
            var expression = LinqExtensions.True<IntentMappingEntity>();
            var intentIdSet = new HashSet<long>(intentIds);
            expression = expression.And(t => intentIdSet.Contains(t.IntentId));
            
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<IntentMappingEntity>> GetPageList(IntentMappingListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list= await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<IntentMappingEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<IntentMappingEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(IntentMappingEntity entity)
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
            await this.BaseRepository().Delete<IntentMappingEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<IntentMappingEntity, bool>> ListFilter(IntentMappingListParam param)
        {
            var expression = LinqExtensions.True<IntentMappingEntity>();
            if (param != null)
            {
                if (param.IntentId.HasValue)
                {
                    expression = expression.And(t => t.IntentId == param.IntentId.Value);
                }
            }
            return expression;
        }
        #endregion
    }
}
