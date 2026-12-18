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
    /// 日 期：2026-03-31 16:19
    /// 描 述：服务类
    /// </summary>
    public class MCPToolTestCaseStepRelationshipService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<MCPToolTestCaseStepRelationshipEntity>> GetList(MCPToolTestCaseStepRelationshipListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<MCPToolTestCaseStepRelationshipEntity>> GetPageList(MCPToolTestCaseStepRelationshipListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<MCPToolTestCaseStepRelationshipEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<MCPToolTestCaseStepRelationshipEntity>(id);
        }

        public async Task<List<MCPToolTestCaseStepRelationshipEntity>> GetListByTestCaseStepIds(List<long> testCaseStepIds)
        {
            if (testCaseStepIds == null || testCaseStepIds.Count == 0)
                return new List<MCPToolTestCaseStepRelationshipEntity>();

            var idsSet = new HashSet<long>(testCaseStepIds);
            var expression = LinqExtensions.True<MCPToolTestCaseStepRelationshipEntity>();
            expression = expression.And(t => idsSet.Contains(t.TestCaseStepId));
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(MCPToolTestCaseStepRelationshipEntity entity)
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
            await this.BaseRepository().Delete<MCPToolTestCaseStepRelationshipEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<MCPToolTestCaseStepRelationshipEntity, bool>> ListFilter(MCPToolTestCaseStepRelationshipListParam param)
        {
            var expression = LinqExtensions.True<MCPToolTestCaseStepRelationshipEntity>();
            if (param != null)
            {
                if (param.MCPToolId > 0)
                {
                    expression = expression.And(t => t.MCPToolId == param.MCPToolId);
                }
                if (param.EnvironmentId > 0)
                {
                    expression = expression.And(t => t.EnvironmentId == param.EnvironmentId);
                }
                if (param.TestCaseStepId > 0)
                {
                    expression = expression.And(t => t.TestCaseStepId == param.TestCaseStepId);
                }
                if (param.TestCaseId > 0)
                {
                    expression = expression.And(t => t.TestCaseId == param.TestCaseId);
                }
            }
            return expression;
        }
        #endregion
    }
}
