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
    /// 日 期：2025-05-22 09:54
    /// 描 述：服务类
    /// </summary>
    public class AIWorkFlowService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<AIWorkFlowEntity>> GetList(AIWorkFlowListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<AIWorkFlowEntity>> GetPageList(AIWorkFlowListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<AIWorkFlowEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<AIWorkFlowEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(AIWorkFlowEntity entity)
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
            await this.BaseRepository().Delete<AIWorkFlowEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<AIWorkFlowEntity, bool>> ListFilter(AIWorkFlowListParam param)
        {
            var expression = LinqExtensions.True<AIWorkFlowEntity>();
            if (param != null)
            {
                if (!string.IsNullOrWhiteSpace(param.Name))
                {
                    expression = expression.And(a => a.Name.Contains(param.Name));
                }
                if (param.ProjectId != null)
                {
                    expression = expression.And(a => a.ProjectId == param.ProjectId);
                }
                if (param.WorkFlowEnum != null)
                {
                    expression = expression.And(a => a.WorkFlowEnum == param.WorkFlowEnum);
                }
            }
            return expression;
        }
        #endregion
    }
}
