using System;
using System.Linq;
using System.Linq.Expressions;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Data.Common;
using Microsoft.Data.SqlClient;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;

namespace YiSha.Service.AIMCPPlaywright
{
    public class ExecutionTraceService : RepositoryFactory
    {
        #region Get Data
        public async Task<List<ExecutionTraceEntity>> GetList(ExecutionTraceListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.OrderByDescending(e => e.StartTime).ToList();
        }

        public async Task<ExecutionTraceEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<ExecutionTraceEntity>(id);
        }

        public async Task<List<ExecutionTraceEntity>> GetByRunGuid(string runGuid)
        {
            var expression = LinqExtensions.True<ExecutionTraceEntity>();
            expression = expression.And(e => e.RunGuid == runGuid);
            expression = expression.And(e => e.BaseIsDelete == 0);
            var list = await this.BaseRepository().FindList(expression);
            return list.OrderBy(e => e.StartTime).ToList();
        }

        public async Task<ExecutionTraceEntity> GetLastFailureTrace(long testCaseId, long suiteId)
        {
            var expression = LinqExtensions.True<ExecutionTraceEntity>();
            expression = expression.And(e => e.TestCaseId == testCaseId);
            expression = expression.And(e => e.SuiteId == suiteId);
            expression = expression.And(e => e.Status == "Failed");
            expression = expression.And(e => e.BaseIsDelete == 0);
            var list = await this.BaseRepository().FindList(expression);
            return list.OrderByDescending(e => e.StartTime).FirstOrDefault();
        }

        public async Task<List<ExecutionTraceEntity>> GetByRunBatchGuid(string runBatchGuid)
        {
            var expression = LinqExtensions.True<ExecutionTraceEntity>();
            expression = expression.And(e => e.RunGuid == runBatchGuid);
            expression = expression.And(e => e.BaseIsDelete == 0);
            var list = await this.BaseRepository().FindList(expression);
            return list.OrderBy(e => e.StartTime).ToList();
        }
        #endregion

        #region Submit Data
        public async Task SaveForm(ExecutionTraceEntity entity)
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
            await this.BaseRepository().Delete<ExecutionTraceEntity>(idArr);
        }

        public async Task DeleteByTestCaseAndSuiteAsync(long testCaseId, long suiteId)
        {
            const string sql = @"update [dbo].[ExecutionTraceEntity]
                                 set BaseIsDelete=1, BaseModifyTime=GETDATE()
                                 where TestCaseId=@TestCaseId
                                   and SuiteId=@SuiteId
                                   and BaseIsDelete=0";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@TestCaseId", testCaseId),
                new SqlParameter("@SuiteId", suiteId)
            };
            await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        /// <summary>
        /// P-Fix-TraceCleanupByRunGuid: soft-delete all traces of one RunGuid.
        /// RunGuid is stable for the lifetime of a reused RunHistory record
        /// (MCPPlaywright-RunGuid-Stability-Spec.md Option C), so re-enqueue must
        /// wipe previous waves under the same RunGuid. The TestCaseId+SuiteId
        /// cleanup cannot match historical orphan rows written with SuiteId=0
        /// (SuiteId drift); deleting by RunGuid is immune to that drift.
        /// </summary>
        public async Task DeleteByRunGuidAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return;
            const string sql = @"update [dbo].[ExecutionTraceEntity]
                                 set BaseIsDelete=1, BaseModifyTime=GETDATE()
                                 where RunGuid=@RunGuid
                                   and BaseIsDelete=0";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@RunGuid", runGuid)
            };
            await this.BaseRepository().ExecuteBySql(sql, parameters);
        }
        #endregion

        #region Private Methods
        private Expression<Func<ExecutionTraceEntity, bool>> ListFilter(ExecutionTraceListParam param)
        {
            var expression = LinqExtensions.True<ExecutionTraceEntity>();
            if (param != null)
            {
                if (!string.IsNullOrEmpty(param.RunGuid))
                {
                    expression = expression.And(e => e.RunGuid == param.RunGuid);
                }
                if (param.SuiteId.HasValue)
                {
                    expression = expression.And(e => e.SuiteId == param.SuiteId.Value);
                }
                if (param.TestCaseId.HasValue)
                {
                    expression = expression.And(e => e.TestCaseId == param.TestCaseId.Value);
                }
                if (!string.IsNullOrEmpty(param.Phase))
                {
                    expression = expression.And(e => e.Phase == param.Phase);
                }
                if (!string.IsNullOrEmpty(param.Status))
                {
                    expression = expression.And(e => e.Status == param.Status);
                }
            }
            return expression;
        }
        #endregion
    }
}
