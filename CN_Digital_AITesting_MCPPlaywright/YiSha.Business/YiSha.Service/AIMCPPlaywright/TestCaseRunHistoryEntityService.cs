using System;
using System.Collections.Generic;
using System.Data.Common;
using System.Linq;
using System.Linq.Expressions;
using System.Text;
using System.Threading.Tasks;
using Microsoft.Data.SqlClient;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-08-19 15:14
    /// 描 述：服务类
    /// </summary>
    public class TestCaseRunHistoryEntityService : RepositoryFactory
    {

        #region 获取数据
        /// <summary>
        /// 获取需要运行的TestCaseRunHistoryEntity数据
        /// </summary>
        /// <returns></returns>
        public async Task<TestCaseRunHistoryEntity> GetNeedToRunTestCase(long testCaseId)
        {
            //查找未运行的
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            expression = expression.And(w => w.RunStatus == Enum.AIMCPPlaywright.TestCaseRunStatus.NoStart && w.TestCaseId == testCaseId);
            //按照Priority倒序BaseModifyTime顺序 排序
            var testCaseRunHistoryEntity = this.BaseRepository().IQueryable(expression).FirstOrDefault();

            return testCaseRunHistoryEntity;
        }
        /// <summary>
        /// 获取需要运行的TestCaseRunHistoryEntity数据
        /// </summary>
        /// <returns></returns>
        public async Task<TestCaseRunHistoryEntity> GetNeedToRunTestCase(ScreenNameEnum runType, long? projectId)
        {
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            expression = expression.And(w => w.RunStatus == Enum.AIMCPPlaywright.TestCaseRunStatus.NoStart);
            if (projectId.HasValue)
            {
                expression = expression.And(w => w.ProjectId == projectId);
            }
            // P-Fix-OrderByChain: EF Core 第二个 OrderBy 会覆盖第一个！
            // 旧逻辑 .OrderByDescending(Priority).OrderBy(BaseModifyTime) 实际只按 BaseModifyTime 排序，
            // Priority 完全失效，导致高优先级 case 被低优先级 case 抢占调度槽位。
            // 修复：用 ThenBy 串联，让 Priority 倒序为主，BaseModifyTime 升序为辅。
            var testCaseRunHistoryEntity = this.BaseRepository()
                .IQueryable(expression)
                .OrderByDescending(o => o.Priority)
                .ThenBy(o => o.BaseModifyTime)
                .FirstOrDefault();

            return testCaseRunHistoryEntity;
        }

        public async Task<List<TestCaseRunHistoryEntity>> GetList(TestCaseRunHistoryParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        /// <summary>
        /// P1-Fix-SlowAutoJobSql: count-only query for AutoJob concurrency check.
        ///
        /// Replaces GetList() in PostTestCaseToAIAgentJob for the concurrency-check
        /// path. GetList() SELECT * (including ActualResult Base64 large column, often
        /// 1MB+) which caused 18s+ SQL on Azure SQL with cross-region latency and
        /// exhausted the ADO.NET connection pool, blocking case execution.
        ///
        /// This method only returns lightweight fields needed for the timeout filter
        /// (r.BaseCreateTime, r.TestCaseId, r.RunGuid) — actual_count is computed
        /// by the caller via .Count(predicate) on the lightweight list.
        ///
        /// Evidence: 2026-07-19 22:18:12.4149 WARN 耗时的Sql:
        ///   SELECT [t].[Id], [t].[ActualResult], [t].[AgentAccountId], ...
        ///   FROM [TestCaseRunHistoryEntity] AS [t]
        ///   WHERE [t].[ProjectId] = @p0 AND [t].[RunStatus] IN (2, 5)
        /// (18s wall time, exhausted DB pool, blocked d225c03f Step 6 by 18s)
        ///
        /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md P1 Slow AutoJob SQL.
        ///
        /// P1-Fix-2: projectId made nullable to support MarkStaleNoStartAsBlockedAsync
        /// which scans all projects' NoStart cases. Without this, every AutoJob tick
        /// loads hundreds of NoStart rows × ActualResult column (potentially GB-scale).
        /// </summary>
        public async Task<List<TestCaseRunHistoryEntity>> GetRunningLightListByProjectAsync(
            long? projectId,
            List<TestCaseRunStatus> runningStatuses)
        {
            if (runningStatuses == null || runningStatuses.Count == 0)
            {
                return new List<TestCaseRunHistoryEntity>();
            }

            // Build predicate: RunStatus IN (...) [+ optional ProjectId]
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            if (projectId.HasValue && projectId.Value > 0)
            {
                expression = expression.And(a => a.ProjectId == projectId.Value);
            }
            expression = expression.And(a => runningStatuses.Contains(a.RunStatus));

            // Project only the lightweight fields needed by AutoJob.
            // Caller (PostTestCaseToAIAgentJob / MarkStaleNoStartAsBlockedAsync) only needs
            // BaseCreateTime, TestCaseId, RunGuid, RunStatus, StartRunTime — NOT
            // ActualResult/TestStepComplete/IssueSummary large columns.
            // F3: RunBatchGuid + TestName are small columns added for the downstream
            // failure cascade (fail-fast propagation) invoked from the zombie/ghost/
            // stale-NoStart cleanup paths.
            var lightweight = this.BaseRepository()
                .IQueryable(expression)
                .Select(a => new TestCaseRunHistoryEntity
                {
                    Id = a.Id,
                    TestCaseId = a.TestCaseId,
                    RunGuid = a.RunGuid,
                    RunBatchGuid = a.RunBatchGuid,
                    TestName = a.TestName,
                    RunStatus = a.RunStatus,
                    RunResult = a.RunResult,
                    StartRunTime = a.StartRunTime,
                    LastStepTime = a.LastStepTime,
                    EndRunTime = a.EndRunTime,
                    BaseCreateTime = a.BaseCreateTime,
                    BaseModifyTime = a.BaseModifyTime,
                    ProjectId = a.ProjectId,
                    SuiteId = a.SuiteId,
                    // Explicitly DO NOT include ActualResult/TestStepComplete/IssueSummary
                    // (large columns). Default values are null/0 — caller does not access them.
                })
                .ToList();

            return await Task.FromResult(lightweight);
        }

        /// <summary>
        /// P-Fix-LiveBatchSweep: Lightweight projection query filtered by RunBatchGuid list.
        /// Used by MarkStaleNoStartAsBlockedAsync to assess batch liveness (any row Running,
        /// or any row BaseModifyTime updated recently) before sweeping stale NoStart cases.
        /// Same lightweight projection as GetRunningLightListByProjectAsync — no large columns.
        /// </summary>
        public async Task<List<TestCaseRunHistoryEntity>> GetLightListByBatchGuidsAsync(List<string> runBatchGuids)
        {
            if (runBatchGuids == null || runBatchGuids.Count == 0)
            {
                return new List<TestCaseRunHistoryEntity>();
            }

            var guids = runBatchGuids
                .Where(g => !string.IsNullOrEmpty(g))
                .Distinct()
                .ToList();
            if (guids.Count == 0)
            {
                return new List<TestCaseRunHistoryEntity>();
            }

            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            expression = expression.And(a => guids.Contains(a.RunBatchGuid));

            var lightweight = this.BaseRepository()
                .IQueryable(expression)
                .Select(a => new TestCaseRunHistoryEntity
                {
                    Id = a.Id,
                    TestCaseId = a.TestCaseId,
                    RunGuid = a.RunGuid,
                    RunBatchGuid = a.RunBatchGuid,
                    TestName = a.TestName,
                    RunStatus = a.RunStatus,
                    RunResult = a.RunResult,
                    StartRunTime = a.StartRunTime,
                    EndRunTime = a.EndRunTime,
                    BaseCreateTime = a.BaseCreateTime,
                    BaseModifyTime = a.BaseModifyTime,
                    ProjectId = a.ProjectId,
                    SuiteId = a.SuiteId
                })
                .ToList();

            return await Task.FromResult(lightweight);
        }

        public async Task<List<TestCaseRunHistoryEntity>> GetPageList(TestCaseRunHistoryParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<TestCaseRunHistoryEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestCaseRunHistoryEntity>(id);
        }
        /// <summary>
        /// <summary>
        /// P0-Perf-LockTestCaseQuery: 仅投影 Lock 门禁所需字段，避免 SELECT * 拉取 ActualResult/TestStepComplete。
        /// Tier A: 强制按 (TestCaseId + EnvironmentId + SuiteId) 取最新一条，避免跨 Suite 误锁。
        /// </summary>
        public async Task<TestCaseRunHistoryEntity> GetLatestForLockGateAsync(long testCaseId, long environmentId, long suiteId)
        {
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            expression = expression.And(a => a.TestCaseId == testCaseId);
            if (!environmentId.IsNullOrZero())
            {
                expression = expression.And(a => a.EnvironmentId == environmentId);
            }
            expression = expression.And(a => a.SuiteId == suiteId);

            var lightweight = this.BaseRepository()
                .IQueryable(expression)
                .OrderByDescending(a => a.BaseModifyTime)
                .Select(a => new TestCaseRunHistoryEntity
                {
                    Id = a.Id,
                    TestCaseId = a.TestCaseId,
                    EnvironmentId = a.EnvironmentId,
                    SuiteId = a.SuiteId,
                    RunGuid = a.RunGuid,
                    RunResult = a.RunResult,
                    IsLockQuery = a.IsLockQuery,
                    BaseModifyTime = a.BaseModifyTime,
                })
                .FirstOrDefault();

            return await Task.FromResult(lightweight);
        }

        public async Task<TestCaseRunHistoryEntity> GetEntity(long testCaseId, long environmentId, long suiteId = 0)
        {
            /* P-Fix-StrictTripleQuery: query strictly by three-tuple identity.
             * Per user spec: (TestCaseId + EnvironmentId + SuiteId) uniquely identifies
             * one RunHistory record. If any one of the three doesn't match, return null
             * (meaning "never run in this environment/suite combination").
             *
             * Previous code had a fallback (removed) that dropped the environmentId filter
             * when the primary query returned null. This caused cross-environment pollution:
             * a case run in env=prod would be visible when the user opened the case with
             * env=staging selected, showing stale results from the wrong environment.
             *
             * The fallback was originally added because fetchAndSetEnvironmentId could resolve
             * to a different environmentId than the one used for the run. The correct fix for
             * that issue is on the frontend (ensuring environmentId is correctly resolved),
             * not on the backend by silently borrowing data from another environment. */
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            expression = expression.And(a => a.TestCaseId == testCaseId);
            if (!environmentId.IsNullOrZero())
            {
                expression = expression.And(a => a.EnvironmentId == environmentId);
            }
            if (suiteId > 0)
            {
                expression = expression.And(a => a.SuiteId == suiteId);
            }
            var result = this.BaseRepository().IQueryable(expression).OrderByDescending(o => o.BaseModifyTime).FirstOrDefault();

            return result;
        }

        private const string DisplayRunStatusSqlTemplate = @"
WITH ValidIds AS (
    SELECT Id FROM TestCaseEntity WHERE Id IN ({0})
),
Ranked AS (
    SELECT TestCaseId, Id, EnvironmentId, RunResult, RunStatus, IsLockQuery,
           IsMonitor, StartRunTime, EndRunTime, RunGuid, ScreenName,
           TestStepComplete, PostResult, BaseCreateTime, BaseModifyTime,
           ROW_NUMBER() OVER (
               PARTITION BY TestCaseId
               ORDER BY BaseModifyTime DESC
           ) AS RowNum
    FROM TestCaseRunHistoryEntity
    WHERE TestCaseId IN (SELECT Id FROM ValidIds){1}
)
SELECT
    vi.Id AS TestCaseId,
    r.Id,
    r.EnvironmentId,
    ISNULL(r.RunResult, 0) AS RunResult,
    ISNULL(r.RunStatus, 0) AS RunStatus,
    ISNULL(r.IsLockQuery, 0) AS IsLockQuery,
    ISNULL(r.IsMonitor, 0) AS IsMonitor,
    r.StartRunTime,
    r.EndRunTime,
    r.RunGuid,
    r.ScreenName,
    r.TestStepComplete,
    r.PostResult,
    r.BaseCreateTime
FROM ValidIds vi
LEFT JOIN Ranked r ON vi.Id = r.TestCaseId AND r.RowNum = 1";

        private const string DisplayRunStatusSummarySqlTemplate = @"
WITH ValidIds AS (
    SELECT Id FROM TestCaseEntity WHERE Id IN ({0})
),
Ranked AS (
    SELECT TestCaseId, RunResult, RunStatus,
           ROW_NUMBER() OVER (
               PARTITION BY TestCaseId
               ORDER BY BaseModifyTime DESC
           ) AS RowNum
    FROM TestCaseRunHistoryEntity
    WHERE TestCaseId IN (SELECT Id FROM ValidIds){1}
)
SELECT
    vi.Id AS TestCaseId,
    ISNULL(r.RunResult, 0) AS RunResult,
    ISNULL(r.RunStatus, 0) AS RunStatus
FROM ValidIds vi
LEFT JOIN Ranked r ON vi.Id = r.TestCaseId AND r.RowNum = 1";

        public async Task<DisplayRunStatus> GetDisplayStatus(long testCaseId, long environmentId, long suiteId = 0)
        {
            var ids = new List<long> { testCaseId };
            var batch = await GetDisplayStatusBatch(ids, environmentId, suiteId);
            return batch.TryGetValue(testCaseId, out var status) ? status : null;
        }

        public async Task<Dictionary<long, DisplayRunStatus>> GetDisplayStatusBatch(List<long> testCaseIds, long? environmentId = null, long? suiteId = null)
        {
            var result = new Dictionary<long, DisplayRunStatus>();
            if (testCaseIds == null || !testCaseIds.Any())
            {
                return result;
            }

            var idsStr = string.Join(",", testCaseIds.Distinct());
            var clauses = new List<string>();
            var parameters = new List<DbParameter>();
            if (environmentId.HasValue && environmentId.Value > 0)
            {
                clauses.Add(" AND EnvironmentId = @EnvId");
                parameters.Add(new SqlParameter("@EnvId", environmentId.Value));
            }
            if (suiteId.HasValue && suiteId.Value > 0)
            {
                clauses.Add(" AND SuiteId = @SuiteId");
                parameters.Add(new SqlParameter("@SuiteId", suiteId.Value));
            }
            string envClause = string.Join("", clauses);
            var sql = string.Format(DisplayRunStatusSqlTemplate, idsStr, envClause);

            var list = await this.BaseRepository().FindList<DisplayRunStatus>(sql, parameters.ToArray());
            foreach (var item in list)
            {
                result[item.TestCaseId] = item;
            }
            return result;
        }

        public async Task<Dictionary<long, DisplayRunStatus>> GetDisplayStatusSummaryBatch(List<long> testCaseIds, long? environmentId = null, long? suiteId = null)
        {
            var result = new Dictionary<long, DisplayRunStatus>();
            if (testCaseIds == null || !testCaseIds.Any())
            {
                return result;
            }

            var idsStr = string.Join(",", testCaseIds.Distinct());
            var clauses = new List<string>();
            var parameters = new List<DbParameter>();
            if (environmentId.HasValue && environmentId.Value > 0)
            {
                clauses.Add(" AND EnvironmentId = @EnvId");
                parameters.Add(new SqlParameter("@EnvId", environmentId.Value));
            }
            if (suiteId.HasValue && suiteId.Value > 0)
            {
                clauses.Add(" AND SuiteId = @SuiteId");
                parameters.Add(new SqlParameter("@SuiteId", suiteId.Value));
            }
            string envClause = string.Join("", clauses);
            var sql = string.Format(DisplayRunStatusSummarySqlTemplate, idsStr, envClause);

            var list = await this.BaseRepository().FindList<DisplayRunStatus>(sql, parameters.ToArray());
            foreach (var item in list)
            {
                result[item.TestCaseId] = item;
            }
            return result;
        }

        public async Task<TestCaseRunHistoryEntity> GetEntityByRunGuid(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return null;
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            expression = expression.And(a => a.RunGuid == runGuid);
            return this.BaseRepository().IQueryable(expression).FirstOrDefault();
        }

        public async Task<TestCaseRunHistoryEntity> GetLatestByTestCaseId(long testCaseId)
        {
            // Sort by BaseModifyTime DESC: RunHistory is reused via SaveForm Update,
            // BaseCreateTime stays at initial creation and cannot reflect latest run.
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            expression = expression.And(a => a.TestCaseId == testCaseId);
            return this.BaseRepository().IQueryable(expression).OrderByDescending(o => o.BaseModifyTime).FirstOrDefault();
        }

        public async Task<TestCaseRunHistoryEntity> GetEntityWithAiAnalysis(long testCaseId, long environmentId)
        {
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            expression = expression.And(a => a.TestCaseId == testCaseId);
            if (!environmentId.IsNullOrZero())
            {
                expression = expression.And(a => a.EnvironmentId == environmentId);
            }
            expression = expression.And(a =>
                (!string.IsNullOrEmpty(a.IssueSummary) || !string.IsNullOrEmpty(a.AiSuggestion)));
            return this.BaseRepository().IQueryable(expression).OrderByDescending(o => o.BaseModifyTime).FirstOrDefault();
        }

        public async Task<TestCaseRunHistoryEntity> GetLatestByTestCaseAndSuite(long testCaseId, long suiteId)
        {
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            expression = expression.And(a => a.TestCaseId == testCaseId);
            expression = expression.And(a => a.SuiteId == suiteId);
            return this.BaseRepository().IQueryable(expression).OrderByDescending(o => o.BaseModifyTime).FirstOrDefault();
        }

        public async Task<TestCaseRunHistoryEntity> GetWithAiAnalysis(long testCaseId, long suiteId)
        {
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            expression = expression.And(a => a.TestCaseId == testCaseId);
            expression = expression.And(a => a.SuiteId == suiteId);
            expression = expression.And(a =>
                (!string.IsNullOrEmpty(a.IssueSummary) || !string.IsNullOrEmpty(a.AiSuggestion)));
            return this.BaseRepository().IQueryable(expression).OrderByDescending(o => o.BaseModifyTime).FirstOrDefault();
        }

        public async Task<List<TestCaseRunHistoryEntity>> GetListByTestCaseIds(List<long> testCaseIds, long environmentId, long suiteId = 0)
        {
            if (testCaseIds == null || !testCaseIds.Any())
            {
                return new List<TestCaseRunHistoryEntity>();
            }
            
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            var testCaseIdSet = new HashSet<long>(testCaseIds);
            expression = expression.And(a => testCaseIdSet.Contains(a.TestCaseId));
            if (!environmentId.IsNullOrZero())
            {
                expression = expression.And(a => a.EnvironmentId == environmentId);
            }
            if (suiteId > 0)
            {
                expression = expression.And(a => a.SuiteId == suiteId);
            }
            
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(TestCaseRunHistoryEntity entity)
        {
            if (entity.Id.IsNullOrZero())
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
            else
            {
                await entity.Modify();
                await ProtectHeartbeatBeforeUpdateAsync(entity);
                await this.BaseRepository().UpdateAllField(entity);
            }
        }

        /// <summary>
        /// P-Fix-LastStepTimeOverwrite (root fix, 2026-08-31):
        /// CommitTrans -> SetEntityDefaultValue fills unset DateTime? properties with
        /// epoch-0 (GlobalConstant.DefaultTime) on INSERT, and mutates the in-memory
        /// instance. When that instance is later saved via UpdateAllField (full-row
        /// overwrite), the stale epoch-0 value clobbers the live per-step heartbeat
        /// persisted by UpdateLastStepTimeAsync — regardless of which execution path
        /// (orchestrator direct-run or workflow/closed-loop job) performs the save.
        ///
        /// P-Fix-NullHeartbeat (2026-09-01): NULL must be protected exactly like
        /// epoch-0. DB evidence (batch run 2026-09-01 05:46, 10/10 finished rows):
        /// the closed-loop job writes the heartbeat via UpdateLastStepTimeAsync and
        /// then finalizes via SaveForm with the entity it loaded BEFORE that write;
        /// on freshly-inserted rows that entity carries LastStepTime=NULL and the
        /// full-row save clobbered the live heartbeat to NULL. The earlier "null =
        /// explicit rerun reset, passes through" contract was wrong: a NoStart row
        /// carrying the previous run's heartbeat is harmless (zombie detection only
        /// inspects Running rows; the new run's first heartbeat overwrites it).
        ///
        /// Single choke-point guard replacing per-caller backfill patches:
        /// - epoch-0 or NULL incoming value means "never set" -> never overwrite the DB heartbeat;
        /// - a real timestamp passes through unchanged.
        /// </summary>
        private async Task ProtectHeartbeatBeforeUpdateAsync(TestCaseRunHistoryEntity entity)
        {
            if (entity.LastStepTime.HasValue && entity.LastStepTime.Value > GlobalConstant.DefaultTime) return;
            var dbHeartbeat = await GetLastStepTimeAsync(entity.RunGuid);
            if (dbHeartbeat.HasValue && dbHeartbeat.Value > GlobalConstant.DefaultTime)
            {
                entity.LastStepTime = dbHeartbeat;
            }
        }
        public async Task SaveForm(List<TestCaseRunHistoryEntity> entitys)
        {
            var insertList = new List<TestCaseRunHistoryEntity>();
            var updateList = new List<TestCaseRunHistoryEntity>();
            foreach (var entity in entitys)
            {
                if (entity.Id.IsNullOrZero())
                {
                    await entity.Create();
                    insertList.Add(entity);
                }
                else
                {
                    await entity.Modify();
                    updateList.Add(entity);
                }
            }
            if (insertList.Any())
            {
                await this.BaseRepository().Insert(insertList);
            }
            if (updateList.Any())
            {
                await this.BaseRepository().Update(updateList);
            }
        }

        public async Task<int> UpdateIsLockQueryByTestCaseIdAsync(long testCaseId, bool isLockQuery)
        {
            string sql = "UPDATE TestCaseRunHistoryEntity SET IsLockQuery = @IsLockQuery, BaseModifyTime = GETDATE(), BaseVersion = 0 WHERE TestCaseId = @TestCaseId";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@IsLockQuery", isLockQuery ? 1 : 0),
                new SqlParameter("@TestCaseId", testCaseId)
            };
            return await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        /// <summary>
        /// P-Fix-LastStepTimeOverwrite (2026-08-31): read the persisted LastStepTime
        /// (per-step heartbeat) for the given runGuid, so the completion save can
        /// backfill the in-memory entity before SaveForm's UpdateAllField overwrites
        /// it with a stale value (epoch-0 default from EF SetEntityDefaultValue on
        /// Insert, or the value read when the run started).
        /// </summary>
        public async Task<DateTime?> GetLastStepTimeAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return null;
            var entity = await this.BaseRepository().FindEntity<TestCaseRunHistoryEntity>(
                e => e.RunGuid == runGuid);
            return entity?.LastStepTime;
        }

        /// <summary>
        /// Spec: single-owner-session-lifecycle/spec.md Change 3
        /// Update only LastStepTime field (per-step heartbeat) for the given runGuid.
        /// Avoids full SaveForm to minimize DB round-trips during step loop.
        /// </summary>
        public async Task<int> UpdateLastStepTimeAsync(string runGuid, DateTime stepTime)
        {
            if (string.IsNullOrEmpty(runGuid)) return 0;
            // P-Fix-LastStepTimeFinishedGuard (2026-08-31): the per-step heartbeat races with
            // the case-completion save; a late heartbeat landing AFTER the row was already
            // persisted as Finished (RunStatus=3) left LastStepTime > EndRunTime. Refuse to
            // touch terminal rows via a single atomic guarded UPDATE.
            string sql = "UPDATE TestCaseRunHistoryEntity SET LastStepTime = @LastStepTime WHERE RunGuid = @RunGuid AND RunStatus <> @FinishedStatus";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@LastStepTime", stepTime),
                new SqlParameter("@RunGuid", runGuid),
                new SqlParameter("@FinishedStatus", (int)TestCaseRunStatus.Finished)
            };
            int affected = await this.BaseRepository().ExecuteBySql(sql, parameters);
            if (affected == 0)
            {
                // 0 rows can also mean "runGuid not found" — only log an actual rejection.
                var finishedRow = await this.BaseRepository().FindEntity<TestCaseRunHistoryEntity>(
                    e => e.RunGuid == runGuid && e.RunStatus == TestCaseRunStatus.Finished);
                if (finishedRow != null)
                {
                    LogHelper.Debug($"[RunHistoryService] P-Fix-LastStepTimeFinishedGuard: late heartbeat rejected, run already Finished (runGuid={runGuid})");
                }
            }
            return affected;
        }

        /// <summary>
        /// Tier A: 仅更新指定 Suite 下的 RunHistory.IsLockQuery，避免跨 Suite 污染。
        /// </summary>
        public async Task<int> UpdateIsLockQueryBySuiteAsync(long testCaseId, long suiteId, bool isLockQuery)
        {
            string sql = "UPDATE TestCaseRunHistoryEntity SET IsLockQuery = @IsLockQuery, BaseModifyTime = GETDATE(), BaseVersion = 0 WHERE TestCaseId = @TestCaseId AND SuiteId = @SuiteId";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@IsLockQuery", isLockQuery ? 1 : 0),
                new SqlParameter("@TestCaseId", testCaseId),
                new SqlParameter("@SuiteId", suiteId)
            };
            return await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<TestCaseRunHistoryEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<TestCaseRunHistoryEntity, bool>> ListFilter(TestCaseRunHistoryParam param)
        {
            var expression = LinqExtensions.True<TestCaseRunHistoryEntity>();
            if (param != null)
            {
                if (!param.TestCaseId.IsNullOrZero())
                {
                    expression = expression.And(w => w.TestCaseId == param.TestCaseId);
                }
                if (!param.EnvironmentId.IsNullOrZero())
                {
                    expression = expression.And(w => w.EnvironmentId == param.EnvironmentId);
                }
                if (param.EnvironmentIds != null && param.EnvironmentIds.Any())
                {
                    var environmentIdSet = new HashSet<long>(param.EnvironmentIds.Distinct());
                    expression = expression.And(w => environmentIdSet.Contains(w.EnvironmentId));
                }
                if (!string.IsNullOrWhiteSpace(param.ProjectId))
                {
                    expression = expression.And(w => w.ProjectId == param.ProjectId.ParseToLong());
                }
                if (param.TestCaseIdList != null && param.TestCaseIdList.Count > 0)
                {
                    expression = expression.And(w => param.TestCaseIdList.Contains(w.TestCaseId));
                }
                if (param.RunStatus != null && param.RunStatus.Any())
                {
                    expression = expression.And(x => param.RunStatus.Contains(x.RunStatus));
                }
                if (!string.IsNullOrEmpty(param.DeferredReason))
                {
                    expression = expression.And(x => x.DeferredReason == param.DeferredReason);
                }
                if (param.IsLockQuery == true)
                {
                    expression = expression.And(x => x.IsLockQuery == true);
                }
                if (!param.SuiteId.IsNullOrZero())
                {
                    expression = expression.And(w => w.SuiteId == param.SuiteId);
                }
            }
            return expression;
        }
        #endregion

        #region 轻量队列查询
        private const string QueueDisplayItemsSqlTemplate = @"
WITH Ranked AS (
    SELECT rh.Id, rh.TestCaseId, rh.EnvironmentId, rh.TestCaseDetail, rh.Module, rh.Priority, rh.Status,
           rh.ExpectedResult, rh.ActualResult, rh.RunResult, rh.RunStatus, rh.RunGuid, rh.IsLockQuery,
           rh.MD5, rh.IsMonitor, rh.StartRunTime, rh.EndRunTime, rh.PostResult,
           COALESCE(NULLIF(rh.TestName, ''), tc.TestName) AS TestName,
           COALESCE(NULLIF(rh.TestId, ''), tc.TestId) AS TestId,
           rh.ProjectId, rh.LibraryId, rh.FileUploadId, rh.TestPhase,
           ROW_NUMBER() OVER (
               PARTITION BY rh.TestCaseId, rh.EnvironmentId
               ORDER BY rh.BaseModifyTime DESC
           ) AS RowNum
    FROM TestCaseRunHistoryEntity rh
    LEFT JOIN TestCaseEntity tc ON rh.TestCaseId = tc.Id
    WHERE {0}
)
SELECT Id, TestCaseId, EnvironmentId, TestCaseDetail, Module, Priority, Status,
       ExpectedResult, ActualResult, RunResult, RunStatus, RunGuid, IsLockQuery,
       MD5, IsMonitor, StartRunTime, EndRunTime, PostResult, TestName, TestId, ProjectId,
       LibraryId, FileUploadId, TestPhase
FROM Ranked
WHERE RowNum = 1
  AND RunStatus IN (1, 2, 3, 4)"; // P7: include Finished=3 for pass/fail counts

        public async Task<List<QueueDisplayItem>> GetQueueDisplayItems(long projectId)
        {
            string whereClause;
            var parameters = new List<DbParameter>();
            if (projectId > 0)
            {
                whereClause = "rh.ProjectId = @ProjectId";
                parameters.Add(new SqlParameter("@ProjectId", projectId));
            }
            else
            {
                whereClause = "1=1";
            }

            var sql = string.Format(QueueDisplayItemsSqlTemplate, whereClause);
            var list = await this.BaseRepository().FindList<QueueDisplayItem>(sql, parameters.ToArray());
            return list.ToList();
        }

        /// <summary>
        /// P7 (autojob-and-queue-redesign/spec.md v1.1.2):
        /// SQL template for Suite-level batch progress aggregation.
        /// Groups by (RunStatus, RunResult) to produce aggregate counts.
        /// Keyed by SuiteId — CLI batch run writes RunHistory.SuiteId via
        /// CliRunBLL.TriggerBatchRunAsync.
        /// </summary>
        private const string SuiteBatchProgressSqlTemplate = @"
SELECT
    RunStatus,
    RunResult,
    COUNT(*) AS Cnt
FROM TestCaseRunHistoryEntity
WHERE SuiteId = @SuiteId
  AND BaseIsDelete = 0
GROUP BY RunStatus, RunResult
ORDER BY RunStatus, RunResult;";

        /// <summary>
        /// P7: SQL template for per-case list within a Suite, Running-first sort.
        /// </summary>
        private const string SuiteBatchCasesSqlTemplate = @"
SELECT TOP 500
    rh.Id,
    rh.TestCaseId,
    rh.SuiteId,
    rh.EnvironmentId,
    rh.RunStatus,
    rh.RunResult,
    rh.RunGuid,
    rh.StartRunTime,
    rh.EndRunTime,
    rh.BaseCreateTime,
    rh.BaseModifyTime,
    tc.TestName AS TestName
FROM TestCaseRunHistoryEntity rh
LEFT JOIN TestCaseEntity tc ON rh.TestCaseId = tc.Id
WHERE rh.SuiteId = @SuiteId
  AND rh.BaseIsDelete = 0
ORDER BY
    CASE rh.RunStatus
        WHEN 2 THEN 0   -- Running first
        WHEN 1 THEN 1   -- NoStart
        WHEN 4 THEN 2   -- Deferred
        WHEN 3 THEN 3   -- Finished
        WHEN 0 THEN 4   -- NoRun
        ELSE 5
    END,
    rh.BaseModifyTime DESC;";

        /// <summary>
        /// P7: Returns aggregate counts grouped by (RunStatus, RunResult) for a Suite.
        /// </summary>
        public async Task<List<SuiteBatchProgressAggregate>> GetSuiteBatchProgressAsync(long suiteId)
        {
            var parameters = new List<DbParameter>
            {
                new SqlParameter("@SuiteId", suiteId)
            };
            var list = await this.BaseRepository().FindList<SuiteBatchProgressAggregate>(
                SuiteBatchProgressSqlTemplate, parameters.ToArray());
            return list.ToList();
        }

        /// <summary>
        /// P7: Returns per-case list for a Suite, Running-first sort.
        /// </summary>
        public async Task<List<SuiteBatchCaseItem>> GetSuiteBatchCasesAsync(long suiteId)
        {
            var parameters = new List<DbParameter>
            {
                new SqlParameter("@SuiteId", suiteId)
            };
            var list = await this.BaseRepository().FindList<SuiteBatchCaseItem>(
                SuiteBatchCasesSqlTemplate, parameters.ToArray());
            return list.ToList();
        }

        /// <summary>
        /// Task 6 (batch-run-zero-pass-rate-fix): SQL template for aggregate counts
        /// grouped by (RunStatus, RunResult) across ALL suites (no SuiteId filter).
        /// Used by the SuiteIndex aggregate cards (Pass/Fail/Running/NoStart).
        /// </summary>
        private const string AllSuitesBatchProgressSqlTemplate = @"
SELECT
    RunStatus,
    RunResult,
    COUNT(*) AS Cnt
FROM TestCaseRunHistoryEntity
WHERE BaseIsDelete = 0
GROUP BY RunStatus, RunResult
ORDER BY RunStatus, RunResult;";

        /// <summary>
        /// Task 6: SQL template that counts distinct suites with at least one
        /// Running case (RunStatus=2). Used by the "Active Batch Runs" card.
        /// </summary>
        private const string ActiveBatchRunsCountSqlTemplate = @"
SELECT COUNT(DISTINCT SuiteId) AS Cnt
FROM TestCaseRunHistoryEntity
WHERE RunStatus = 2
  AND BaseIsDelete = 0
  AND SuiteId > 0;";

        /// <summary>
        /// Task 6: Returns aggregate counts grouped by (RunStatus, RunResult)
        /// across ALL suites. Consumed by SuiteBatchProgressService.GetAllSuitesBatchProgressAsync.
        /// </summary>
        public async Task<List<SuiteBatchProgressAggregate>> GetAllSuitesBatchProgressAsync()
        {
            var list = await this.BaseRepository().FindList<SuiteBatchProgressAggregate>(
                AllSuitesBatchProgressSqlTemplate, new DbParameter[] { });
            return list.ToList();
        }

        /// <summary>
        /// Task 6: Returns count of distinct suites that currently have at least
        /// one Running (RunStatus=2) case — i.e. the number of active batch runs.
        /// </summary>
        public async Task<int> GetActiveBatchRunsCountAsync()
        {
            var list = await this.BaseRepository().FindList<SuiteBatchProgressAggregate>(
                ActiveBatchRunsCountSqlTemplate, new DbParameter[] { });
            return list.FirstOrDefault()?.Cnt ?? 0;
        }

        /// <summary>
        /// Task 11: SQL template for currently-running cases (RunStatus=2)
        /// across ALL suites. JOINs TestCaseEntity to obtain TestCaseName.
        /// Reuses existing TestCaseRunHistoryEntity fields only — no new columns.
        /// Ordered by StartRunTime DESC so the most recently started runs appear first.
        /// </summary>
        private const string LiveRunsSqlTemplate = @"
SELECT TOP 200
    rh.Id,
    rh.TestCaseId,
    rh.SuiteId,
    rh.Module,
    rh.RunGuid,
    rh.StartRunTime,
    rh.BaseModifyTime,
    COALESCE(NULLIF(rh.TestName, ''), tc.TestName) AS TestName
FROM TestCaseRunHistoryEntity rh
LEFT JOIN TestCaseEntity tc ON rh.TestCaseId = tc.Id
WHERE rh.RunStatus = 2
  AND rh.BaseIsDelete = 0
ORDER BY rh.StartRunTime DESC;";

        /// <summary>
        /// Task 11: Returns currently-running cases (RunStatus=2) across ALL
        /// suites. Consumed by the SuiteIndex "Live Runs / 实时运行" card.
        /// SuiteName is resolved in the controller via GetCachedSuiteTestCaseMap.
        /// </summary>
        public async Task<List<LiveRunItem>> GetLiveRunsAsync()
        {
            var list = await this.BaseRepository().FindList<LiveRunItem>(
                LiveRunsSqlTemplate, new DbParameter[] { });
            return list.ToList();
        }
        #endregion
    }

    public class QueueDisplayItem
    {
        public long? Id { get; set; }
        public long TestCaseId { get; set; }
        public long EnvironmentId { get; set; }
        public string TestCaseDetail { get; set; }
        public string Module { get; set; }
        public int Priority { get; set; }
        public string Status { get; set; }
        public string ExpectedResult { get; set; }
        public string ActualResult { get; set; }
        public int RunResult { get; set; }
        public int RunStatus { get; set; }
        public string RunGuid { get; set; }
        public bool IsLockQuery { get; set; }
        public string MD5 { get; set; }
        public bool IsMonitor { get; set; }
        public DateTime? StartRunTime { get; set; }
        public DateTime? EndRunTime { get; set; }
        public string PostResult { get; set; }
        public string TestName { get; set; }
        public string TestId { get; set; }
        public long ProjectId { get; set; }
        public long LibraryId { get; set; }
        public long FileUploadId { get; set; }
        public string TestPhase { get; set; }
    }

    /// <summary>
    /// P7: Aggregate count row for Suite batch progress.
    /// </summary>
    public class SuiteBatchProgressAggregate
    {
        public int RunStatus { get; set; }
        public int RunResult { get; set; }
        public int Cnt { get; set; }
    }

    /// <summary>
    /// P7: Per-case row for Suite batch case list (Running-first sort).
    /// </summary>
    public class SuiteBatchCaseItem
    {
        public long Id { get; set; }
        public long TestCaseId { get; set; }
        public long SuiteId { get; set; }
        public long EnvironmentId { get; set; }
        public int RunStatus { get; set; }
        public int RunResult { get; set; }
        public string RunGuid { get; set; }
        public DateTime? StartRunTime { get; set; }
        public DateTime? EndRunTime { get; set; }
        public DateTime? BaseCreateTime { get; set; }
        public DateTime? BaseModifyTime { get; set; }
        public string TestName { get; set; }
    }

    /// <summary>
    /// Task 11: A currently-running case (RunStatus=2) across all suites.
    /// SuiteName is populated in the controller via GetCachedSuiteTestCaseMap.
    /// </summary>
    public class LiveRunItem
    {
        public long Id { get; set; }
        public long TestCaseId { get; set; }
        public long SuiteId { get; set; }
        public string Module { get; set; }
        public string RunGuid { get; set; }
        public DateTime? StartRunTime { get; set; }
        public DateTime? BaseModifyTime { get; set; }
        public string TestName { get; set; }
        /// <summary>Resolved in controller (TestCaseId → SuiteName).</summary>
        public string SuiteName { get; set; }
    }
}
