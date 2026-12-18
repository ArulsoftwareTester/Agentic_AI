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
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunHistory;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-01-29 16:13
    /// 描 述：服务类
    /// </summary>
    public class BatchRunService : RepositoryFactory
    {
        #region 获取数据
        public async Task<List<BatchRunEntity>> GetList(BatchRunListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<BatchRunEntity>> GetPageList(BatchRunListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<BatchRunEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<BatchRunEntity>(id);
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(BatchRunEntity entity)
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
            await this.BaseRepository().Delete<BatchRunEntity>(idArr);
        }

        public async Task<List<TestCaseRunHistoryLockedOutput>> GetTestCaseRunHistoryByBatch(string batchId, string environmentId)
        {
            string sql = $@"SELECT Id, TestCaseId, RunStatus, RunResult  
                            FROM [dbo].[TestCaseRunHistoryEntity] 
                            WHERE TestCaseId IN (
		                            SELECT Id
		                            FROM [dbo].[TestCaseEntity]
		                            WHERE Module IN (
				                            SELECT DISTINCT Module
				                            FROM [dbo].[BatchRunRelationShipEntity]
				                            WHERE BatchRunId = {batchId}
			                            )
			                            AND IsLockQuery = 1
	                            )
	                            AND EnvironmentId = {environmentId}";
            var result = await this.BaseRepository().FindList<TestCaseRunHistoryLockedOutput>(sql);
            return [.. result];
        }
        #endregion

        #region 私有方法
        private Expression<Func<BatchRunEntity, bool>> ListFilter(BatchRunListParam param)
        {
            var expression = LinqExtensions.True<BatchRunEntity>();
            if (param != null)
            {
                if (param.RunStatus != null)
                {
                    expression = expression.And(a => a.RunStatus == param.RunStatus);
                }
                if (param.ProjectId.HasValue)
                {
                    expression = expression.And(a => a.ProjectId == param.ProjectId);
                }
                if (param.EnvironmentId>0)
                {
                    expression = expression.And(a => a.EnvironmentId == param.EnvironmentId);
                }
                if (param.batchRunId>0)
                {
                    expression = expression.And(a => a.Id == param.batchRunId);
                }
            }
            return expression;
        }
        #endregion
    }
}
