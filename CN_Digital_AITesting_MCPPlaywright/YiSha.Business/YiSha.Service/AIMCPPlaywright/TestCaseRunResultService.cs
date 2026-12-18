using System;
using System.Linq;
using System.Text;
using System.Data.Common;
using Microsoft.Data.SqlClient;
using Microsoft.EntityFrameworkCore;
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
    /// 日 期：2025-05-12 10:04
    /// 描 述：服务类
    /// </summary>
    public class TestCaseRunResultService : RepositoryFactory
    {
        #region 获取数据
        public virtual async Task<List<TestCaseRunResultEntity>> GetList(TestCaseRunResultListParam param)
        {
            var expression = ListFilter(param);
            /* P-Fix-Ordering: ORDER BY Id ASC to guarantee stable insertion order.
             * Without this, SQL Server returns records in non-deterministic order,
             * causing step results to be mismatched to wrong step numbers in UI.
             * Id is auto-increment → Id ASC = insertion order. */
            var list = await this.BaseRepository().FindList(expression);
            return list.OrderBy(x => x.Id).ToList();
        }

        /// <summary>
        /// P-Perf-SlowApi: 专为 GetTestCaseRunResult API 视图设计的轻量查询。
        /// 使用 EF Core 投影排除 TestScript（单次 run 可达 5.5MB）和 GenPhase_TestScript 大字段，
        /// 将 7-10 秒慢查询降到 100ms 级别。
        /// API 只使用：Id, TestSteps, ExpectResult, ActualResult, ScreenShortUrl, DomeFileUrl,
        /// UseMCPToolCall, MCPToolCallInput 等小字段，不需要 TestScript/GenPhase_TestScript。
        /// </summary>
        public async Task<List<TestCaseRunResultEntity>> GetListForApiView(TestCaseRunResultListParam param)
        {
            var expression = ListFilter(param);
            var dbContext = this.BaseRepository().db.dbContext;
            var query = dbContext.Set<TestCaseRunResultEntity>()
                .Where(expression)
                .AsNoTracking()
                .Select(x => new TestCaseRunResultEntity
                {
                    Id = x.Id,
                    EnvironmentId = x.EnvironmentId,
                    TestCaseId = x.TestCaseId,
                    RunGuid = x.RunGuid,
                    LogicalRunGuid = x.LogicalRunGuid,
                    Scheme = x.Scheme,
                    TestCase = x.TestCase,
                    Certificate = x.Certificate,
                    TestSteps = x.TestSteps,
                    ExpectResult = x.ExpectResult,
                    // P-Perf: TestScript 排除（5.5MB/19条 是慢查询根因）
                    ActualResult = x.ActualResult,
                    MCPToolCallName = x.MCPToolCallName,
                    MCPToolCallInput = x.MCPToolCallInput,
                    UseMCPToolCall = x.UseMCPToolCall,
                    DomeFileUrl = x.DomeFileUrl,
                    ScreenShortUrl = x.ScreenShortUrl,
                    // P-Perf: GenPhase_TestScript 排除（可能也很大）
                    SuiteId = x.SuiteId,
                    BaseCreateTime = x.BaseCreateTime,
                    BaseModifyTime = x.BaseModifyTime,
                    BaseCreatorId = x.BaseCreatorId,
                    BaseModifierId = x.BaseModifierId,
                    BaseVersion = x.BaseVersion,
                    BaseIsDelete = x.BaseIsDelete
                });
            var list = await query.ToListAsync();
            return list.OrderBy(x => x.Id).ToList();
        }

        public async Task<List<TestCaseRunResultEntity>> GetPageList(TestCaseRunResultListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TestCaseRunResultEntity> GetLastEntity(string BatchDetailId)
        {
            string sql = "select top 1 * from [dbo].[TestCaseRunResultEntity] where RunGuid=@BatchDetailId order by BaseCreateTime desc";
            var parameters = new DbParameter[] { new SqlParameter("@BatchDetailId", BatchDetailId ?? string.Empty) };
            var list = await this.BaseRepository().FindList<TestCaseRunResultEntity>(sql, parameters);
            return list.FirstOrDefault();
        }
        /// <summary>
        /// （Suit页面）锁定testcase 的脚本
        /// 
        /// 【重要】Lock 操作会复制 TestCaseRunResultEntity 的数据到 LockTestCaseQueryEntity
        /// 包括 GenPhase_TestScript 字段，确保 Lock 后的执行能获取到模板
        /// 
        /// 【数据来源】
        /// 复制所有属于该 RunGuid 的 TestCaseRunResultEntity 记录
        /// 每条记录对应一个测试步骤，确保所有步骤都被正确锁定
        /// 
        /// 【修复】
        /// 1. 先删除该 TestCaseId 对应的旧 Lock 记录，避免重复
        /// 2. 复制所有属于该 RunGuid 的记录，而不是只复制最新的一条
        /// </summary>
        /// <param name="RunGuid">运行GUID，对应一次测试运行</param>
        /// <param name="TestCaseId">测试用例ID</param>
        /// <param name="environmentId">环境ID</param>
        /// <returns></returns>
        public async Task<TData> LockTestCaseQuery(string RunGuid, long TestCaseId, string environmentId)
        {
            try
            {
                string deleteSql = $"delete from [dbo].[LockTestCaseQueryEntity] where TestCaseId={TestCaseId}";
                await this.BaseRepository().ExecuteBySql(deleteSql);
                
                string sql = @"insert into [dbo].[LockTestCaseQueryEntity](id,TestCaseId,Scheme,TestCase,[Certificate],TestSteps,ExpectResult,TestScript,ActualResult,[Url],TokenConsume,RunGuid,DomeFileUrl,EnvironmentId,GenPhase_TestScript,MCPToolCallName,MCPToolCallInput,UseMCPToolCall,ScreenShortUrl,DiagnosticReport) select id,@TestCaseId,Scheme,TestCase,[Certificate],TestSteps,ExpectResult,TestScript,ActualResult,[Url],TokenConsume,RunGuid,DomeFileUrl,@EnvironmentId,GenPhase_TestScript,MCPToolCallName,MCPToolCallInput,UseMCPToolCall,ScreenShortUrl,DiagnosticReport from [dbo].[TestCaseRunResultEntity] where RunGuid=@RunGuid order by BaseCreateTime asc";
                var insertParams = new DbParameter[] 
                { 
                    new SqlParameter("@TestCaseId", TestCaseId),
                    new SqlParameter("@EnvironmentId", long.TryParse(environmentId, out long envId) ? envId : (object)DBNull.Value),
                    new SqlParameter("@RunGuid", RunGuid ?? string.Empty)
                };
                var result = await this.BaseRepository().ExecuteBySql(sql, insertParams);
                return new TData() { Tag = 1 };
            }
            catch (Exception ex)
            {
                return new TData() { Tag = 0, Message = ex.Message };
            }

        }
        public async Task<TestCaseRunResultEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestCaseRunResultEntity>(id);
        }

        public async Task<TestCaseRunResultEntity> GetLatestByTestCaseId(long testCaseId)
        {
            string sql = $"select top 1 * from [dbo].[TestCaseRunResultEntity] where TestCaseId={testCaseId} order by BaseCreateTime desc";
            var latestEntity = await this.BaseRepository().FindObject<TestCaseRunResultEntity>(sql);
            return latestEntity;
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(TestCaseRunResultEntity entity)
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
            await this.BaseRepository().Delete<TestCaseRunResultEntity>(idArr);
        }

        /// <summary>
        /// Deletes all run results for one case execution scope without loading
        /// TestScript/GenPhase_TestScript into application memory first.
        /// </summary>
        public async Task<int> DeleteByScopeAsync(long suiteId, long testCaseId, long environmentId)
        {
            const string sql = @"delete from [dbo].[TestCaseRunResultEntity]
                                 where SuiteId=@SuiteId
                                   and TestCaseId=@TestCaseId
                                   and EnvironmentId=@EnvironmentId";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@SuiteId", suiteId),
                new SqlParameter("@TestCaseId", testCaseId),
                new SqlParameter("@EnvironmentId", environmentId)
            };
            return await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        /// <summary>
        /// 根据 RunGuid 更新 DomeFileUrl 字段（MCP 异步上传视频后回调使用）。
        /// 更新该 runGuid 下所有 TestSteps 以 'end' 开头的记录的 DomeFileUrl。
        /// </summary>
        public async Task<int> UpdateDomeFileUrlByRunGuidAsync(string runGuid, string domeFileUrl)
        {
            if (string.IsNullOrEmpty(runGuid))
                return 0;

            try
            {
                string sql = @"update [dbo].[TestCaseRunResultEntity]
                               set DomeFileUrl=@DomeFileUrl
                               where RunGuid=@RunGuid and TestSteps like 'end%'";
                var parameters = new DbParameter[]
                {
                    new SqlParameter("@RunGuid", runGuid),
                    new SqlParameter("@DomeFileUrl", domeFileUrl ?? string.Empty)
                };
                int updated = await this.BaseRepository().ExecuteBySql(sql, parameters);
                return updated;
            }
            catch
            {
                return 0;
            }
        }

        /// <summary>
        /// Invalidate (set to NULL) the GenPhase_TestScript field on RunResult records
        /// for the given TestCaseId. Called whenever TestStepComplete is modified (WriteBack
        /// or direct edit) so that the next run regenerates GenPhase_TestScript via the full
        /// generation path instead of diffing against a stale previous version.
        /// Spec: genphase-testscript-lifecycle-closure/spec.md
        /// </summary>
        /// <param name="testCaseId">TestCaseId (required, always filtered)</param>
        /// <param name="suiteId">Optional scope filter: >0 restricts to this SuiteId</param>
        /// <param name="environmentId">Optional scope filter: >0 restricts to this EnvironmentId</param>
        /// <remarks>
        /// A single TestCaseId can exist under multiple (SuiteId, EnvironmentId) scopes.
        /// Callers that edit the master TestCaseEntity.TestStepComplete template (which is
        /// shared across all scopes) should pass suiteId=0 and environmentId=0 to invalidate
        /// all scopes, because GetPreviousRunData queries by TestCaseId only.
        /// </remarks>
        public async Task<int> ClearGenPhaseTestScriptByTestCaseIdAsync(
            long testCaseId, long suiteId = 0, long environmentId = 0)
        {
            if (testCaseId <= 0)
                return 0;

            try
            {
                /* Build WHERE clause dynamically: TestCaseId is mandatory;
                 * SuiteId/EnvironmentId are optional scope filters (>0 means apply). */
                var whereBuilder = new StringBuilder(
                    "TestCaseId = @TestCaseId AND GenPhase_TestScript is not null");
                var parameters = new List<DbParameter>
                {
                    new SqlParameter("@TestCaseId", testCaseId)
                };
                if (suiteId > 0)
                {
                    whereBuilder.Append(" AND SuiteId = @SuiteId");
                    parameters.Add(new SqlParameter("@SuiteId", suiteId));
                }
                if (environmentId > 0)
                {
                    whereBuilder.Append(" AND EnvironmentId = @EnvironmentId");
                    parameters.Add(new SqlParameter("@EnvironmentId", environmentId));
                }

                string sql = $"update [dbo].[TestCaseRunResultEntity] set GenPhase_TestScript = null where {whereBuilder}";
                int updated = await this.BaseRepository().ExecuteBySql(sql, parameters.ToArray());
                LogHelper.Info(
                    $"[GenPhaseInvalidation] Cleared {updated} RunResult records for TestCaseId={testCaseId}, SuiteId={suiteId}, EnvironmentId={environmentId}");
                return updated;
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"ClearGenPhaseTestScriptByTestCaseIdAsync failed: TestCaseId={testCaseId}, SuiteId={suiteId}, EnvironmentId={environmentId}, Error={ex.Message}");
                return 0;
            }
        }

        /// <summary>
        /// Deletes stale RunResult rows under the SAME RunGuid from previous attempts.
        ///
        /// P-Fix-RunGuidResidue (2026-08-30): since P-Fix-StopButtonGuidConsistency keeps
        /// RunGuid stable across retries (same TestCaseId+EnvironmentId+SuiteId triple),
        /// PurgeOldRunResultsAsync (RunGuid &lt;&gt; @KeepRunGuid) no longer removes rows from
        /// earlier attempts under the same RunGuid. FinalizeRunStatus then aggregates those
        /// stale failed step rows into the current attempt's verdict, producing false
        /// "One or more steps did not pass" results (evidence: runGuid=db93325f, steps 1-4
        /// all passed at 09:36 but stale 09:13/09:21 failure rows flipped the verdict).
        ///
        /// Safe to call at new-attempt start: RouteDecision/locked scripts are read from
        /// LockTestCaseQueryEntity (not RunResult), and the reentry lock guarantees no
        /// concurrent writer for the same triple.
        /// </summary>
        public async Task<int> DeleteStaleRowsByRunGuidAsync(string runGuid, long testCaseId)
        {
            if (string.IsNullOrEmpty(runGuid) || testCaseId <= 0)
                return 0;

            try
            {
                const string sql = @"delete from [dbo].[TestCaseRunResultEntity]
                                     where RunGuid=@RunGuid and TestCaseId=@TestCaseId";
                var parameters = new DbParameter[]
                {
                    new SqlParameter("@RunGuid", runGuid),
                    new SqlParameter("@TestCaseId", testCaseId)
                };
                int deleted = await this.BaseRepository().ExecuteBySql(sql, parameters);
                return deleted;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"DeleteStaleRowsByRunGuidAsync failed: RunGuid={runGuid}, TestCaseId={testCaseId}, Error={ex.Message}");
                return 0;
            }
        }

        /// <summary>
        /// 清理同一 Suite + TestCaseId + EnvironmentId 的旧 RunResult 记录，只保留最新一次 run 的结果。
        /// 在新 run 开始时调用，避免 RunResult 表无限膨胀。
        /// 保留策略：按 SuiteId + TestCaseId + EnvironmentId 分组，只保留最新 RunGuid 对应的记录。
        /// （不同环境可以有不同的 run 结果，所以 EnvironmentId 也作为分组键）
        /// </summary>
        public async Task<int> PurgeOldRunResultsAsync(long suiteId, long testCaseId, string keepRunGuid, long environmentId = 0)
        {
            if (suiteId <= 0 || testCaseId <= 0 || string.IsNullOrEmpty(keepRunGuid))
                return 0;

            try
            {
                /* 删除同一 Suite + TestCaseId + EnvironmentId 下、RunGuid 不等于当前 keepRunGuid 的所有记录 */
                string sql;
                DbParameter[] parameters;
                if (environmentId > 0)
                {
                    sql = @"delete from [dbo].[TestCaseRunResultEntity] 
                            where SuiteId=@SuiteId and TestCaseId=@TestCaseId and EnvironmentId=@EnvironmentId and RunGuid<>@KeepRunGuid";
                    parameters = new DbParameter[]
                    {
                        new SqlParameter("@SuiteId", suiteId),
                        new SqlParameter("@TestCaseId", testCaseId),
                        new SqlParameter("@EnvironmentId", environmentId),
                        new SqlParameter("@KeepRunGuid", keepRunGuid)
                    };
                }
                else
                {
                    sql = @"delete from [dbo].[TestCaseRunResultEntity] 
                            where SuiteId=@SuiteId and TestCaseId=@TestCaseId and RunGuid<>@KeepRunGuid";
                    parameters = new DbParameter[]
                    {
                        new SqlParameter("@SuiteId", suiteId),
                        new SqlParameter("@TestCaseId", testCaseId),
                        new SqlParameter("@KeepRunGuid", keepRunGuid)
                    };
                }
                int deleted = await this.BaseRepository().ExecuteBySql(sql, parameters);
                return deleted;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"PurgeOldRunResultsAsync failed: SuiteId={suiteId}, TestCaseId={testCaseId}, EnvironmentId={environmentId}, KeepRunGuid={keepRunGuid}, Error={ex.Message}");
                return 0;
            }
        }
        #endregion

        #region 私有方法
        private Expression<Func<TestCaseRunResultEntity, bool>> ListFilter(TestCaseRunResultListParam param)
        {
            var expression = LinqExtensions.True<TestCaseRunResultEntity>();
            if (param != null)
            {
                if (!string.IsNullOrEmpty(param.RunGuid))
                {
                    expression = expression.And(x => x.RunGuid == param.RunGuid);
                }
                // Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
                // LogicalRunGuid 按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定不变，
                // 用于跨 run 查询最新 RunResult（如前端查询、locked step GenPhase 保留）。
                if (!string.IsNullOrEmpty(param.LogicalRunGuid))
                {
                    expression = expression.And(x => x.LogicalRunGuid == param.LogicalRunGuid);
                }
                if (!param.EnvironmentId.IsNullOrZero())
                {
                    expression = expression.And(x => x.EnvironmentId == param.EnvironmentId);
                }
                if (!param.SuiteId.IsNullOrZero())
                {
                    expression = expression.And(x => x.SuiteId == param.SuiteId);
                }
                if (!param.TestCaseId.IsNullOrZero())
                {
                    expression = expression.And(x => x.TestCaseId == param.TestCaseId);
                }
            }
            return expression;
        }
        #endregion
    }
}
