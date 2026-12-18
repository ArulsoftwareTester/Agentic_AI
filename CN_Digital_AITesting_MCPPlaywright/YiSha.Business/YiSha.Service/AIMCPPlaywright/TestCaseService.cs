using System;
using System.Collections.Generic;
using System.Data;
using System.Data.Common;
using System.Data.SqlClient;
using System.Linq;
using System.Linq.Expressions;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Microsoft.EntityFrameworkCore;
using Newtonsoft.Json;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.BatchRun;
using YiSha.Model.APIInput.TestCase;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.Library;
using YiSha.Model.Result.AIMCPPlaywright.SuiteTestCaseDetai;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-08 14:23
    /// 描 述：服务类
    /// </summary>
    public class TestCaseService : RepositoryFactory
    {
        private TestCaseRunHistoryEntityService testCaseRunHistoryEntityService = new();
        private BreakingChangeAndTestCaseMappingService breakingChangeAndTestCaseMappingService = new();
        #region Sql
        public async Task<TData> MarkAsMonitor(string testCaseIds)
        {
            if (string.IsNullOrEmpty(testCaseIds))
            {
                return new TData { Tag = 0, Message = "testCaseIds cannot be empty" };
            }
            var idList = TextHelper.SplitToArray<long>(testCaseIds, ',');
            if (!idList.Any())
            {
                return new TData { Tag = 0, Message = "No valid test case IDs" };
            }
            var parameters = new List<DbParameter>();
            var placeholders = new List<string>();
            for (int i = 0; i < idList.Length; i++)
            {
                var paramName = $"@Id{i}";
                placeholders.Add(paramName);
                parameters.Add(new Microsoft.Data.SqlClient.SqlParameter(paramName, idList[i]));
            }
            string sql = $"Update [dbo].[TestCaseEntity] set IsMonitor=1 where id in({string.Join(",", placeholders)})";
            var result = await this.BaseRepository().ExecuteBySql(sql, parameters.ToArray());
            return new TData { Tag = 1 };
        }

        // 临时类用于包装字符串结果
        private class StringResult
        {
            public string Module { get; set; }
        }

        // 临时类用于包装 RoleId 结果
        private class RoleResult
        {
            public string RoleId { get; set; }
        }

        public async Task<List<string>> GetDistinctModules(string projectId)
        {
            string sql = "SELECT DISTINCT Module FROM [dbo].[TestCaseEntity] WHERE Module IS NOT NULL AND Module != ''";

            if (!string.IsNullOrEmpty(projectId) && long.TryParse(projectId, out long projectIdLong))
            {
                sql += $" AND ProjectId = {projectIdLong}";
            }

            sql += " ORDER BY Module";

            try
            {
                var resultList = await this.BaseRepository().FindList<StringResult>(sql);
                var moduleList = resultList.Select(r => r.Module).ToList();
                return moduleList;
            }
            catch (Exception ex)
            {
                throw;
            }
        }

        /// <summary>
        /// 获取所有测试用例的 RoleId 列表（去重并按字母顺序排列）。
        /// 用于 /suite 页面 Role 筛选下拉框的选项数据源。
        /// </summary>
        public async Task<List<string>> GetDistinctRoles(string projectId)
        {
            string sql = "SELECT DISTINCT RoleId FROM [dbo].[TestCaseEntity] WHERE RoleId IS NOT NULL AND RoleId != ''";

            if (!string.IsNullOrEmpty(projectId) && long.TryParse(projectId, out long projectIdLong))
            {
                sql += $" AND ProjectId = {projectIdLong}";
            }

            sql += " ORDER BY RoleId";

            try
            {
                var resultList = await this.BaseRepository().FindList<RoleResult>(sql);
                var roleList = resultList.Select(r => r.RoleId).ToList();
                return roleList;
            }
            catch (Exception ex)
            {
                throw;
            }
        }

        /// <summary>
        /// 获取项目总用例数
        /// </summary>
        /// <param name="projectId">项目ID</param>
        /// <returns>项目总用例数</returns>
        // 临时类用于包装计数结果
        private class CountResult
        {
            public int Count { get; set; }
        }

        public async Task<int> GetProjectTestCaseCount(long projectId)
        {
            const string sql = "SELECT COUNT(*) AS Count FROM [dbo].[TestCaseEntity] WHERE ProjectId = @ProjectId";
            var resultList = await this.BaseRepository().FindList<CountResult>(
                sql,
                new DbParameter[] { new Microsoft.Data.SqlClient.SqlParameter("@ProjectId", projectId) });
            return resultList.Any() ? resultList.First().Count : 0;
        }
        #endregion
        #region 获取数据
        public async Task<TestCaseEntity> GetNeedToRunTestCase()
        {
            string sql = "SELECT Top 1 * from [dbo].[TestCaseEntity] where RunStatus=1 order by [Priority] desc, BaseModifyTime asc";
            var result = await this.BaseRepository().FindObject<TestCaseEntity>(sql);
            return result;
        }
        public async Task<TestCaseSummaryEntity> GetSuitTestCaseSummaryData(string TestCaseIds, long? environmentId = null)
        {
            if (string.IsNullOrEmpty(TestCaseIds))
            {
                return new TestCaseSummaryEntity { Count = 0, Pass = 0, Fail = 0, Running = 0, NoStartCount = 0, NoRunCount = 0, CancelledCount = 0 };
            }

            var idList = TextHelper.SplitToArray<long>(TestCaseIds, ',');
            if (!idList.Any())
            {
                return new TestCaseSummaryEntity { Count = 0, Pass = 0, Fail = 0, Running = 0, NoStartCount = 0, NoRunCount = 0, CancelledCount = 0 };
            }

            var parameters = new List<DbParameter>();
            var idPlaceholders = new List<string>();
            for (int i = 0; i < idList.Length; i++)
            {
                var paramName = $"@Id{i}";
                idPlaceholders.Add(paramName);
                parameters.Add(new Microsoft.Data.SqlClient.SqlParameter(paramName, idList[i]));
            }

            string envCondition = "";
            if (environmentId.HasValue && environmentId.Value > 0)
            {
                envCondition = "AND EnvironmentId = @EnvironmentId";
                parameters.Add(new Microsoft.Data.SqlClient.SqlParameter("@EnvironmentId", environmentId.Value));
            }

            string idListStr = string.Join(",", idPlaceholders);
            string sql = $@"SELECT 
                               COUNT(*) AS [Count],
                               SUM(CASE WHEN trh.RunResult = 1 THEN 1 ELSE 0 END) AS [Pass],
                               SUM(CASE WHEN trh.RunResult = 2 THEN 1 ELSE 0 END) AS [Fail],
                               SUM(CASE WHEN trh.RunStatus = 2 THEN 1 ELSE 0 END) AS [Running],
                               SUM(CASE WHEN trh.RunStatus = 1 THEN 1 ELSE 0 END) AS [NoStartCount],
                               SUM(CASE WHEN trh.RunStatus = 0 AND trh.RunResult = 0 THEN 1 ELSE 0 END) AS [NoRunCount],
                               SUM(CASE WHEN trh.RunResult = 3 THEN 1 ELSE 0 END) AS [CancelledCount]
                           FROM (
                               SELECT DISTINCT Id FROM [dbo].[TestCaseEntity] WHERE Id IN ({idListStr})
                           ) AS te
                           LEFT JOIN (
                               SELECT 
                                   TestCaseId, RunResult, RunStatus,
                                   ROW_NUMBER() OVER (PARTITION BY TestCaseId ORDER BY BaseModifyTime DESC) AS RowNum
                               FROM [dbo].[TestCaseRunHistoryEntity]
                               WHERE TestCaseId IN ({idListStr})
                               {envCondition}
                           ) AS trh ON te.Id = trh.TestCaseId AND trh.RowNum = 1";

            var result = (await this.BaseRepository().FindList<TestCaseSummaryEntity>(sql, parameters.ToArray())).FirstOrDefault();

            result ??= new TestCaseSummaryEntity();
            result.Count ??= 0;
            result.Pass ??= 0;
            result.Fail ??= 0;
            result.Running ??= 0;
            result.NoStartCount ??= 0;
            result.NoRunCount ??= 0;
            result.CancelledCount ??= 0;
            return result;
        }
        public async Task<TestCaseSummaryEntity> GetLibraryTestCaseSummaryData(long LibraryId)
        {
            string sql = $@"SELECT 
                               COUNT(*) AS [Count],
                               SUM(CASE WHEN trh.RunResult = 1 THEN 1 ELSE 0 END) AS [Pass],
                               SUM(CASE WHEN trh.RunResult = 2 THEN 1 ELSE 0 END) AS [Fail],
                               SUM(CASE WHEN trh.RunStatus = 2 THEN 1 ELSE 0 END) AS [Running],
                               SUM(CASE WHEN trh.RunStatus = 1 THEN 1 ELSE 0 END) AS [NoStartCount],
                               SUM(CASE WHEN trh.RunStatus = 0 AND trh.RunResult = 0 THEN 1 ELSE 0 END) AS [NoRunCount],
                               SUM(CASE WHEN trh.RunResult = 3 THEN 1 ELSE 0 END) AS [CancelledCount]
                           FROM (
                               SELECT DISTINCT Id FROM [dbo].[TestCaseEntity] WHERE LibraryId = {LibraryId}
                           ) AS te
                           LEFT JOIN (
                               SELECT 
                                   TestCaseId, RunResult, RunStatus,
                                   ROW_NUMBER() OVER (PARTITION BY TestCaseId ORDER BY EndRunTime DESC, BaseCreateTime DESC) AS RowNum
                               FROM [dbo].[TestCaseRunHistoryEntity]
                               WHERE TestCaseId IN (SELECT Id FROM [dbo].[TestCaseEntity] WHERE LibraryId = {LibraryId})
                           ) AS trh ON te.Id = trh.TestCaseId AND trh.RowNum = 1";

            var result = await this.BaseRepository().FindObject<TestCaseSummaryEntity>(sql);

            result ??= new TestCaseSummaryEntity();
            result.Count ??= 0;
            result.Pass ??= 0;
            result.Fail ??= 0;
            result.Running ??= 0;
            result.NoStartCount ??= 0;
            result.NoRunCount ??= 0;
            result.CancelledCount ??= 0;
            return result;
        }

        public async Task<List<LibraryTestCaseSummaryEntity>> GetLibraryTestCaseSummaryDataBatch(List<long> libraryIds)
        {
            if (libraryIds == null || libraryIds.Count == 0)
                return new List<LibraryTestCaseSummaryEntity>();

            var distinctLibraryIds = libraryIds.Distinct().ToList();
            var parameters = new List<DbParameter>();
            var libraryIdSelects = new List<string>();

            for (int i = 0; i < distinctLibraryIds.Count; i++)
            {
                var paramName = $"@LibraryId{i}";
                libraryIdSelects.Add($"SELECT {paramName} AS LibraryId");
                parameters.Add(new Microsoft.Data.SqlClient.SqlParameter(paramName, distinctLibraryIds[i]));
            }

            var sql = $@"
WITH RequestedLibraries AS (
    {string.Join(" UNION ALL ", libraryIdSelects)}
),
LibraryTestCases AS (
    SELECT tc.Id AS TestCaseId,
           tc.LibraryId
    FROM TestCaseEntity tc
    INNER JOIN RequestedLibraries rl ON rl.LibraryId = tc.LibraryId
    WHERE tc.Id IS NOT NULL
),
RankedHistory AS (
    SELECT ltc.LibraryId,
           rh.TestCaseId,
           rh.RunResult,
           rh.RunStatus,
           ROW_NUMBER() OVER (
               PARTITION BY rh.TestCaseId
               ORDER BY rh.EndRunTime DESC, rh.BaseCreateTime DESC
           ) AS RowNum
    FROM LibraryTestCases ltc
    INNER JOIN TestCaseRunHistoryEntity rh ON rh.TestCaseId = ltc.TestCaseId
)
SELECT rl.LibraryId,
       COUNT(ltc.TestCaseId) AS [Count],
       SUM(CASE WHEN rh.RunResult = 1 THEN 1 ELSE 0 END) AS [Pass],
       SUM(CASE WHEN rh.RunResult = 2 THEN 1 ELSE 0 END) AS [Fail],
       SUM(CASE WHEN rh.RunStatus = 2 THEN 1 ELSE 0 END) AS [Running],
       SUM(CASE WHEN rh.RunStatus = 1 THEN 1 ELSE 0 END) AS [NoStartCount],
       SUM(CASE WHEN rh.RunStatus = 0 AND rh.RunResult = 0 THEN 1 ELSE 0 END) AS [NoRunCount],
       SUM(CASE WHEN rh.RunResult = 3 THEN 1 ELSE 0 END) AS [CancelledCount]
FROM RequestedLibraries rl
LEFT JOIN LibraryTestCases ltc ON ltc.LibraryId = rl.LibraryId
LEFT JOIN RankedHistory rh ON rh.LibraryId = ltc.LibraryId
    AND rh.TestCaseId = ltc.TestCaseId
    AND rh.RowNum = 1
GROUP BY rl.LibraryId";

            var summaries = await this.BaseRepository().FindList<LibraryTestCaseSummaryEntity>(sql, parameters.ToArray());
            return summaries.ToList();
        }
        public async Task<List<TestCaseEntity>> GetList(TestCaseListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<TestCaseEntity>> GetPageList(TestCaseListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }
        /// <summary>
        /// （Suit页面）获取testcase 列表,增加环境Id入参
        /// </summary>
        /// <param name="param"></param>
        /// <param name="pagination"></param>
        /// <returns></returns>
        public async Task<List<TestCaseModel>> GetSuiteTestCasePageList(TestCaseListParam param, Pagination pagination)
        {
            List<TestCaseEntity> testCaseEntities;
            List<long> filteredTestCaseIds = null;

            // 如果提供了RunResult参数，先获取所有符合条件的TestCaseId
            if (!string.IsNullOrEmpty(param.RunResult) && System.Enum.TryParse<TestCaseRunResult>(param.RunResult, out TestCaseRunResult targetRunResult))
            {
                /* P-Fix-RunResultSuiteFilter (2026-09-01): filter by EnvironmentId AND
                 * SuiteId — same clauses as the Status pre-query below and as
                 * GetDisplayStatusSummaryBatch (which backs the TopHead Pass/Fail stats).
                 *
                 * Before this fix the RunResult pre-query had NO SuiteId filter, so the
                 * click-to-filter result set (e.g. Fail=549) diverged from the TopHead
                 * stat number (Fail=61, computed with SuiteId filter) whenever RunHistory
                 * rows were created with SuiteId=0 (batch triggers that omit SuiteId).
                 * One filter, one counting rule: both surfaces must pick the same "latest row". */
                var sqlParams = new List<DbParameter>();
                var clauses = new List<string>();
                if (!string.IsNullOrEmpty(param.EnvironmentId))
                {
                    clauses.Add(" AND EnvironmentId = @EnvId");
                    sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter("@EnvId", param.EnvironmentId.ParseToLong()));
                }
                if (!string.IsNullOrEmpty(param.SuiteId))
                {
                    clauses.Add(" AND SuiteId = @SuiteId");
                    sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter("@SuiteId", param.SuiteId.ParseToLong()));
                }
                string envClause = string.Join("", clauses);
                sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter("@TargetRunResult", (int)targetRunResult));

                var sql = $@"WITH Ranked AS (
    SELECT TestCaseId, RunResult,
           ROW_NUMBER() OVER (PARTITION BY TestCaseId ORDER BY BaseModifyTime DESC) AS RowNum
    FROM TestCaseRunHistoryEntity
    WHERE 1=1{envClause}
)
SELECT TestCaseId FROM Ranked WHERE RowNum = 1 AND RunResult = @TargetRunResult";

                var runResultTestCaseIds = (await this.BaseRepository().FindList<TestCaseIdResult>(sql, sqlParams.ToArray())).ToList();
                filteredTestCaseIds = runResultTestCaseIds.Select(r => r.TestCaseId).ToList();

                // 6. 如果没有符合条件的数据，直接返回空列表
                if (!filteredTestCaseIds.Any())
                {
                    pagination.TotalCount = 0;
                    return new List<TestCaseModel>();
                }

                // 7. 更新param的TestCaseIds，只查询符合条件的TestCase
                if (param.TestCaseIds != null && param.TestCaseIds.Any())
                {
                    // 合并现有TestCaseIds和筛选后的TestCaseIds，取交集
                    var existingIds = new HashSet<long>(param.TestCaseIds.Select(id => id.ParseToLong()));
                    var intersectionIds = filteredTestCaseIds.Intersect(existingIds).ToList();

                    // 将交集转换回字符串列表
                    param.TestCaseIds = intersectionIds.Select(id => id.ToString()).ToList();
                }
                else
                {
                    // 直接使用筛选后的TestCaseIds
                    param.TestCaseIds = filteredTestCaseIds.Select(id => id.ToString()).ToList();
                }
            }

            // If Status (RunStatus) filter is provided, pre-query TestCaseRunHistoryEntity
            // to find TestCaseIds whose latest run history matches the target RunStatus.
            // Status values: 0=NoRun, 1=NoStart, 2=Running, 3=Finished
            // Supports comma-separated values (e.g. "1,2" for NoStart+Running)
            YiSha.Util.LogHelper.Info($"[GetSuiteTestCasePageList] Status filter check — param.Status='{param.Status}', TestCaseIds.Count={param.TestCaseIds?.Count ?? 0}");
            if (!string.IsNullOrEmpty(param.Status))
            {
                // Parse comma-separated RunStatus values
                var targetStatuses = new List<int>();
                foreach (var s in param.Status.Split(',', StringSplitOptions.RemoveEmptyEntries))
                {
                    if (System.Enum.TryParse<TestCaseRunStatus>(s.Trim(), out TestCaseRunStatus parsed))
                    {
                        targetStatuses.Add((int)parsed);
                    }
                }

                if (targetStatuses.Any())
                {
                    // Build WHERE clause for RunHistory query — must match GetDisplayStatusSummaryBatch logic
                    // (EnvironmentId + SuiteId filter, same as stats query to ensure consistency)
                    var clauses = new List<string>();
                    var sqlParams = new List<DbParameter>();
                    if (!string.IsNullOrEmpty(param.EnvironmentId))
                    {
                        clauses.Add(" AND EnvironmentId = @EnvId");
                        sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter("@EnvId", param.EnvironmentId.ParseToLong()));
                    }
                    if (!string.IsNullOrEmpty(param.SuiteId))
                    {
                        clauses.Add(" AND SuiteId = @SuiteId");
                        sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter("@SuiteId", param.SuiteId.ParseToLong()));
                    }
                    // Limit to Suite's TestCaseIds if available
                    string testCaseIdFilter = "";
                    if (param.TestCaseIds != null && param.TestCaseIds.Any())
                    {
                        var idList = param.TestCaseIds.Select(id => id.ParseToLong()).Distinct().ToList();
                        testCaseIdFilter = $" AND TestCaseId IN ({string.Join(",", idList)})";
                    }
                    // Build IN clause for target statuses
                    var statusInClause = string.Join(",", targetStatuses);

                    var envClause = string.Join("", clauses);
                    var sql = $@"WITH Ranked AS (
    SELECT TestCaseId, RunStatus,
           ROW_NUMBER() OVER (PARTITION BY TestCaseId ORDER BY BaseModifyTime DESC) AS RowNum
    FROM TestCaseRunHistoryEntity
    WHERE 1=1{envClause}{testCaseIdFilter}
)
SELECT TestCaseId FROM Ranked WHERE RowNum = 1 AND RunStatus IN ({statusInClause})";

                    var runStatusTestCaseIds = (await this.BaseRepository().FindList<TestCaseIdResult>(sql, sqlParams.ToArray())).ToList();
                    var statusFilteredIds = runStatusTestCaseIds.Select(r => r.TestCaseId).ToList();

                    if (!statusFilteredIds.Any())
                    {
                        pagination.TotalCount = 0;
                        return new List<TestCaseModel>();
                    }

                    if (param.TestCaseIds != null && param.TestCaseIds.Any())
                    {
                        var existingIds = new HashSet<long>(param.TestCaseIds.Select(id => id.ParseToLong()));
                        var intersectionIds = statusFilteredIds.Intersect(existingIds).ToList();
                        param.TestCaseIds = intersectionIds.Select(id => id.ToString()).ToList();
                    }
                    else
                    {
                        param.TestCaseIds = statusFilteredIds.Select(id => id.ToString()).ToList();
                    }
                }
            }

            // 8. 按更新后的param查询分页数据
            testCaseEntities = await GetPageList(param, pagination);

            // 9. 将TestCaseEntity映射到TestCaseModel
            List<TestCaseModel> testCaseModels = MapToTestCaseModel(testCaseEntities);

            // 9.1 Version master (spec: versioned-baseline-drift-triage, master-data
            // revision): DriftBaselineVersion stores the STABLE VersionCode proxy
            // key; fill VersionName from DriftVersionMasterEntity so renaming the
            // formal version name in the master table flows through the case list.
            // Single query, only when at least one row carries a version stamp.
            if (testCaseModels.Any(m => !string.IsNullOrWhiteSpace(m.DriftBaselineVersion)))
            {
                long versionProjectId = param.ProjectId?.ParseToLong() ?? 0;
                if (versionProjectId > 0)
                {
                    var masterExpression = LinqExtensions.True<DriftVersionMasterEntity>()
                        .And(m => m.ProjectId == versionProjectId);
                    var versionMasters = (await this.BaseRepository().FindList(masterExpression)).ToList();
                    var nameByCode = versionMasters
                        .Where(m => !string.IsNullOrWhiteSpace(m.VersionCode))
                        .GroupBy(m => m.VersionCode.Trim())
                        .ToDictionary(g => g.Key, g => (g.First().DisplayName ?? "").Trim());
                    foreach (var model in testCaseModels)
                    {
                        var code = (model.DriftBaselineVersion ?? "").Trim();
                        if (code != string.Empty && nameByCode.TryGetValue(code, out var versionName))
                        {
                            model.VersionName = versionName;
                        }
                    }
                }
            }

            // 10. 如果有测试用例，更新它们的运行结果和状态
            if (testCaseModels.Count > 0)
            {
                List<long> testCaseIdList = [.. testCaseEntities.Select(s => s.Id.Value)];

                // 查询TestCaseRunHistoryEntity更新TestCaseModel的[RunResult], [RunStatus]
                // 使用统一的 GetDisplayStatusBatch 查询，排序规则：BaseModifyTime DESC
                // 三元组过滤 (TestCaseId + EnvironmentId + SuiteId) 避免跨 Suite 污染
                long? envId = !string.IsNullOrEmpty(param.EnvironmentId) ? param.EnvironmentId.ParseToLong() : null;
                long? suiteId = !string.IsNullOrEmpty(param.SuiteId) ? param.SuiteId.ParseToLong() : null;
                var displayStatusDict = await testCaseRunHistoryEntityService.GetDisplayStatusBatch(testCaseIdList, envId, suiteId);

                Dictionary<long, List<BreakingChangeAndTestCaseMappingEntity>> breakingChangeAndTestCaseMappingEntitieDics = null;
                if (!string.IsNullOrEmpty(param.MapType))
                {
                    BreakingChangeAndTestCaseMappingListParam breakingChangeAndTestCaseMappingListParam = new BreakingChangeAndTestCaseMappingListParam()
                    {
                        Type = param.MapType,
                        TestCaseIdList = [.. testCaseIdList.Select(s => s.ToString())]
                    };
                    List<BreakingChangeAndTestCaseMappingEntity> breakingChangeAndTestCaseMappingEntities = await breakingChangeAndTestCaseMappingService.GetList(breakingChangeAndTestCaseMappingListParam);
                    breakingChangeAndTestCaseMappingEntitieDics = breakingChangeAndTestCaseMappingEntities.GroupBy(g => g.TestCaseID).ToDictionary(k => k.Key, v => v.OrderByDescending(o => o.BaseCreateTime).ToList());
                }

                foreach (var testCaseModel in testCaseModels)
                {
                    if (displayStatusDict.TryGetValue(testCaseModel.LongId, out var displayStatus))
                    {
                        testCaseModel.RunHistoryId = displayStatus.Id ?? 0;
                        testCaseModel.EnvironmentId = displayStatus.EnvironmentId.ToString();
                        testCaseModel.RunResult = (TestCaseRunResult)displayStatus.RunResult;
                        testCaseModel.RunStatus = (TestCaseRunStatus)displayStatus.RunStatus;
                        testCaseModel.PostResult = displayStatus.PostResult;
                        testCaseModel.IsMonitor = displayStatus.IsMonitor;
                        testCaseModel.StartRunTime = displayStatus.StartRunTime;
                        testCaseModel.EndRunTime = displayStatus.EndRunTime;
                        testCaseModel.TestStepComplete = ConvertTestStepComplete(displayStatus.TestStepComplete);
                    }

                    if (breakingChangeAndTestCaseMappingEntitieDics != null && breakingChangeAndTestCaseMappingEntitieDics.ContainsKey(testCaseModel.LongId))
                    {
                        var latestMapping = breakingChangeAndTestCaseMappingEntitieDics[testCaseModel.LongId].FirstOrDefault();
                        if (latestMapping != null)
                        {
                            testCaseModel.Effect = latestMapping.Effect;
                            testCaseModel.MapType = latestMapping.Type;
                            testCaseModel.BrckingChangeId = latestMapping.BreakingChangeID.ToString();
                        }
                    }
                }
            }
            return testCaseModels;
        }

        private string ConvertTestStepComplete(string testStepComplete)
        {
            if (string.IsNullOrEmpty(testStepComplete))
                return null;

            // Phase B: use TscVariableAdapter to decode + strip variable contract fields.
            var steps = TscVariableAdapter.DecodeAndStripVariables(testStepComplete);
            if (steps == null || !steps.Any())
            {
                return null;
            }

            var stepStrings = steps
                .OrderBy(s => s.step_no)
                .Select(s => $"{s.step_no}.{s.action}");

            return string.Join(" ", stepStrings);
        }

        public virtual async Task<TestCaseEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<TestCaseEntity>(id);
        }

        // ── Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 7) ──
        // Data access methods for TestCaseEntity.IntentHints / IntentHintObtainedAt / LlmFallbackEligible.
        // These use targeted SQL UPDATE to avoid clobbering other TestCaseEntity fields via SaveForm.

        /// <summary>
        /// Update TestCaseEntity.IntentHints + IntentHintObtainedAt for a single case.
        /// Spec: Task 7 SubTask 7.4 — used by harness standardize stage to persist IntentHints.
        /// Only touches the 2 IntentHints-related columns (does NOT call SaveForm, which would
        /// require a full entity load + optimistic-lock check + WriteBack reset).
        /// </summary>
        /// <param name="caseId">TestCaseEntity.Id</param>
        /// <param name="intentHintsJson">Serialized IntentHintEntry[] JSON (NULL allowed for clearing).</param>
        /// <param name="obtainedAt">Harness run timestamp (UTC).</param>
        public virtual async Task<int> UpdateIntentHintsFieldsAsync(long caseId, string intentHintsJson, DateTime obtainedAt)
        {
            // P-Fix-TscStaleGuard (2026-08-21): Do NOT update BaseModifyTime here.
            // The harness standardize is NOT a user edit — BaseModifyTime should only be
            // updated by SaveForm (user-initiated edits). The STALE check
            // (BaseModifyTime > IntentHintObtainedAt) relies on this distinction:
            //   - User edits → SaveForm → BaseModifyTime = edit time → STALE if > IntentHintObtainedAt
            //   - Harness standardize → this method → IntentHintObtainedAt = standardize time → FRESH
            // Previously, this method also set BaseModifyTime = @Now, which could cause
            // BaseModifyTime > IntentHintObtainedAt due to time zone differences
            // (@Now = DateTime.Now local, @ObtainedAt = UTC from Python), making cases
            // perpetually STALE and triggering unnecessary re-standardization on every run.
            const string sql = @"
                UPDATE [dbo].[TestCaseEntity]
                SET IntentHints = @IntentHints,
                    IntentHintObtainedAt = @ObtainedAt,
                    BaseVersion = ISNULL(BaseVersion, 0) + 1
                WHERE Id = @Id AND ISNULL(BaseIsDelete, 0) = 0";
            var parameters = new DbParameter[]
            {
                new Microsoft.Data.SqlClient.SqlParameter("@IntentHints", (object)intentHintsJson ?? DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@ObtainedAt", obtainedAt),
                new Microsoft.Data.SqlClient.SqlParameter("@Id", caseId),
            };
            return await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        /// <summary>
        /// Update TestCaseEntity.TestStepComplete for a single case (harness standardize).
        /// Spec: Task 1.2 — direct SQL UPDATE to bypass SaveForm optimistic-lock check,
        /// matching the pattern of UpdateIntentHintsFieldsAsync. This is necessary because
        /// batch_standardizer POSTs IntentHints then TSC in rapid succession, and SaveForm
        /// would reject the second write due to BaseVersion mismatch.
        /// </summary>
        public virtual async Task<int> UpdateTestStepCompleteFieldAsync(long caseId, string testStepCompleteJson)
        {
            // P-Fix-TscStaleGuard (2026-08-21): Do NOT update BaseModifyTime here.
            // The harness standardize calls UpdateIntentHints (sets IntentHintObtainedAt=T1,
            // BaseModifyTime=T1) then UpdateTestStepComplete (previously set BaseModifyTime=T2).
            // Since T2 > T1, the case became STALE on the next run, triggering an unnecessary
            // re-standardize (30-50s per case). By NOT updating BaseModifyTime here, the case
            // stays FRESH (BaseModifyTime=T1 == IntentHintObtainedAt=T1), so subsequent runs
            // skip the harness standardize and use the DB IntentHints directly.
            // BaseModifyTime should only be updated by user-initiated edits (SaveForm), not by
            // harness standardize operations.
            //
            // P-Fix-OptimisticLock (2026-08-21): Do NOT increment BaseVersion here either.
            // Incrementing BaseVersion causes the frontend's stale BaseVersion to fail the
            // optimistic-lock check in SaveForm, producing "Concurrent modification detected"
            // when the user clicks Run Standard after a harness standardize. Since this is a
            // background standardize operation (not a user edit), skipping BaseVersion increment
            // is safe — SaveForm's optimistic lock still protects against concurrent user edits.
            const string sql = @"
                UPDATE [dbo].[TestCaseEntity]
                SET TestStepComplete = @TestStepComplete
                WHERE Id = @Id AND ISNULL(BaseIsDelete, 0) = 0";
            var parameters = new DbParameter[]
            {
                new Microsoft.Data.SqlClient.SqlParameter("@TestStepComplete", (object)testStepCompleteJson ?? DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@Id", caseId),
            };
            return await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        /// <summary>
        /// Update TestCaseEntity.AccountId for a single case (auto-select admin account).
        /// P-Enhance-AutoSelectAdmin (2026-08-21): When OrchestratorEngine selects an account
        /// via the enhanced priority-3 logic (admin/IsDefault/first), persist it to
        /// TestCaseEntity.AccountId so subsequent runs use priority-2 (direct lookup)
        /// instead of re-running the selection logic.
        /// Uses direct SQL UPDATE (no BaseModifyTime/BaseVersion change) to avoid
        /// triggering STALE re-standardize and optimistic-lock conflicts.
        /// </summary>
        public virtual async Task<int> UpdateAccountIdFieldAsync(long caseId, long? accountId)
        {
            const string sql = @"
                UPDATE [dbo].[TestCaseEntity]
                SET AccountId = @AccountId
                WHERE Id = @Id AND ISNULL(BaseIsDelete, 0) = 0";
            var parameters = new DbParameter[]
            {
                new Microsoft.Data.SqlClient.SqlParameter("@AccountId", (object)accountId ?? DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@Id", caseId),
            };
            return await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        /// <summary>
        /// Update TestCaseEntity.LlmFallbackEligible for a single case (UI toggle).
        /// Spec: Task 7 SubTask 7.4 — used by frontend "Allow LLM Fallback" checkbox.
        ///
        /// P-Fix-StaleLoop (2026-09-02): removed "BaseModifyTime = @Now" from the
        /// UPDATE. This method is ALSO called from IntentHintBLL.UpdateIntentHintsAsync
        /// right after UpdateIntentHintsFieldsAsync (harness standardize write-back
        /// chain). With BaseModifyTime bumped here, every harness re-standardize
        /// left BaseModifyTime ~tens of ms AFTER IntentHintObtainedAt, so the case
        /// was PERPETUALLY STALE (BaseModifyTime > IntentHintObtainedAt) and every
        /// subsequent run re-triggered harness re-standardization in an infinite
        /// loop. Evidence: 2026-09-02 DealForce batch — 228/296 cases STALE,
        /// IntentHintObtainedAt=22:52:16.513 vs BaseModifyTime=22:52:16.576 (63ms
        /// later, exactly the UpdateIntentHintsFieldsAsync→SetLlmFallbackEligibleAsync
        /// sequence). BaseModifyTime must only reflect user content edits (same
        /// policy as P-Fix-TscStaleGuard / P-Fix-OptimisticLock) — the fallback
        /// flag is an execution-policy toggle, not a case content edit.
        /// </summary>
        public virtual async Task<int> SetLlmFallbackEligibleAsync(long caseId, bool eligible)
        {
            const string sql = @"
                UPDATE [dbo].[TestCaseEntity]
                SET LlmFallbackEligible = @Eligible,
                    BaseVersion = ISNULL(BaseVersion, 0) + 1
                WHERE Id = @Id AND ISNULL(BaseIsDelete, 0) = 0";
            var parameters = new DbParameter[]
            {
                new Microsoft.Data.SqlClient.SqlParameter("@Eligible", eligible),
                new Microsoft.Data.SqlClient.SqlParameter("@Id", caseId),
            };
            return await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        /// <summary>
        /// Query cases ordered by IntentHintObtainedAt (most-recently-harnessed first).
        /// Spec: Task 7 SubTask 7.6 — GET /api/testcase/by-harness-time endpoint.
        /// Only returns cases with non-NULL IntentHintObtainedAt (legacy cases excluded).
        /// </summary>
        /// <param name="projectId">Optional project filter (NULL = all projects).</param>
        /// <param name="sortOrder">"desc" (default) = newest first; "asc" = oldest first.</param>
        public virtual async Task<List<TestCaseEntity>> GetCasesByHarnessTimeAsync(long? projectId, string sortOrder = "desc")
        {
            var order = string.Equals(sortOrder, "asc", StringComparison.OrdinalIgnoreCase) ? "ASC" : "DESC";
            var sb = new StringBuilder();
            sb.Append(@"
                SELECT TOP 500 *
                FROM [dbo].[TestCaseEntity]
                WHERE BaseIsDelete = 0
                  AND IntentHintObtainedAt IS NOT NULL");
            var parameters = new List<DbParameter>();
            if (projectId.HasValue)
            {
                sb.Append(" AND ProjectId = @ProjectId");
                parameters.Add(new Microsoft.Data.SqlClient.SqlParameter("@ProjectId", projectId.Value));
            }
            sb.AppendFormat(" ORDER BY IntentHintObtainedAt {0}", order);

            var list = await this.BaseRepository().FindList<TestCaseEntity>(sb.ToString(), parameters.ToArray());
            return list.ToList();
        }

        /// <summary>
        /// Query cases filtered by LlmFallbackEligible flag.
        /// Spec: Task 7 SubTask 7.6 — GET /api/testcase/by-llm-eligible endpoint.
        /// </summary>
        /// <param name="projectId">Optional project filter (NULL = all projects).</param>
        /// <param name="eligible">true = cases that allow LLM fallback; false = IntentDirect-only cases.</param>
        public virtual async Task<List<TestCaseEntity>> GetCasesByLlmEligibleAsync(long? projectId, bool eligible)
        {
            var sb = new StringBuilder();
            sb.Append(@"
                SELECT TOP 500 *
                FROM [dbo].[TestCaseEntity]
                WHERE BaseIsDelete = 0
                  AND LlmFallbackEligible = @Eligible");
            var parameters = new List<DbParameter>
            {
                new Microsoft.Data.SqlClient.SqlParameter("@Eligible", eligible),
            };
            if (projectId.HasValue)
            {
                sb.Append(" AND ProjectId = @ProjectId");
                parameters.Add(new Microsoft.Data.SqlClient.SqlParameter("@ProjectId", projectId.Value));
            }
            sb.Append(" ORDER BY BaseModifyTime DESC");

            var list = await this.BaseRepository().FindList<TestCaseEntity>(sb.ToString(), parameters.ToArray());
            return list.ToList();
        }

        /// <summary>
        /// 查询测试用例及关联运行历史
        /// </summary>
        public async Task<List<TestCaseDetailModel>> GetTestCaseWithRunHistoryByIds(
            List<long> testCaseIds,
            long environmentId,
            string sortField = "TestCaseId",
            string sortType = "desc")
        {
            // 校验参数：空列表直接返回空
            if (testCaseIds == null || !testCaseIds.Any())
            {
                return new List<TestCaseDetailModel>();
            }

            var validSortFields = new List<string> { "TestCaseId", "TestCaseName", "RunTime" };
            if (!validSortFields.Contains(sortField)) sortField = "TestCaseId";
            if (sortType.ToLower() != "asc") sortType = "desc";

            string testCaseIdsStr = string.Join(",", testCaseIds.Distinct());

            var sql = $@"
WITH RankedHistory AS (
    SELECT 
        tc.id as TestCaseEntityId,
        tc.TestId AS TestCaseId,
        tc.TestCaseDetail AS Summary,
        tc.TestName AS TestCaseName,
        tc.RoleId AS Role,
        tc.Requestresolution,
        tc.IsAutomation,
        tc.Module,
        rh.RunResult AS RunResult,
        rh.RunStatus AS Status,
        rh.StartRunTime AS RunTime,
        rh.ExpectedResult as ProblemsResult,
        ROW_NUMBER() OVER (PARTITION BY tc.Id ORDER BY rh.BaseCreateTime DESC, rh.EndRunTime DESC) AS RowNum
    FROM TestCaseEntity tc
    LEFT JOIN TestCaseRunHistoryEntity rh ON tc.Id = rh.TestCaseId
    WHERE tc.Id IN ({testCaseIdsStr}) 
    and rh.EnvironmentId = ({environmentId})
)
SELECT * FROM RankedHistory WHERE RowNum = 1
ORDER BY {sortField} {sortType}
";

            var result = await this.BaseRepository().FindList<TestCaseDetailModel>(sql);
            return result.ToList();
        }

        /// <summary>
        /// 根据模块查询测试用例及关联运行历史
        /// </summary>
        public async Task<List<TestCaseDetailModel>> GetTestCaseWithRunHistoryByModules(
            List<string> modules,
            long environmentId,
            string sortField = "TestCaseId",
            string sortType = "desc")
        {
            try
            {
                // 校验参数：空列表直接返回空
                if (modules == null || !modules.Any())
                {
                    return new List<TestCaseDetailModel>();
                }

                // 过滤空模块名
                var validModules = modules.Where(m => !string.IsNullOrEmpty(m)).Distinct().ToList();
                if (!validModules.Any())
                {
                    return new List<TestCaseDetailModel>();
                }

                // 校验排序字段，避免SQL注入
                var validSortFields = new Dictionary<string, string>
                {
                    { "TestCaseId", "TestCaseId" },
                    { "TestCaseName", "TestCaseName" },
                    { "RunTime", "RunTime" }
                };

                string orderByField = validSortFields.ContainsKey(sortField) ? validSortFields[sortField] : validSortFields["TestCaseId"];
                string orderByDirection = (sortType?.ToLower() == "asc") ? "ASC" : "DESC";

                // 构建SQL参数
                var parameters = new List<DbParameter>();
                var modulePlaceholders = new List<string>();

                for (int i = 0; i < validModules.Count; i++)
                {
                    var paramName = $"@Module{i}";
                    modulePlaceholders.Add(paramName);
                    parameters.Add(new DbParameter[] { new Microsoft.Data.SqlClient.SqlParameter(paramName, validModules[i]) }[0]);
                }
                parameters.Add(new Microsoft.Data.SqlClient.SqlParameter("@EnvironmentId", environmentId));
                // 构建SQL查询，使用ROW_NUMBER()函数确保每个测试用例只返回最新的一条运行历史记录
                var sql = $@"
WITH RankedHistory AS (
    SELECT 
        tc.id as TestCaseEntityId,
        tc.TestId AS TestCaseId,
        tc.TestCaseDetail AS Summary,
        tc.TestName AS TestCaseName,
        tc.RoleId AS Role,
        tc.Requestresolution,
        tc.IsAutomation,
        tc.Module,
        rh.RunResult AS RunResult,
        rh.RunStatus AS Status,
        rh.StartRunTime AS RunTime,
        rh.ExpectedResult as ProblemsResult,
        rh.ProblemCategory,
        ROW_NUMBER() OVER (PARTITION BY tc.Id ORDER BY rh.BaseCreateTime DESC, rh.EndRunTime DESC) AS RowNum
    FROM TestCaseEntity tc
    LEFT JOIN TestCaseRunHistoryEntity rh ON tc.Id = rh.TestCaseId AND rh.EnvironmentId = @EnvironmentId
    WHERE tc.Module IN ({string.Join(", ", modulePlaceholders)})
)
SELECT * FROM RankedHistory WHERE RowNum = 1
ORDER BY {orderByField} {orderByDirection}
";

                // 调用项目统一的仓储方法
                var result = await this.BaseRepository().FindList<TestCaseDetailModel>(sql, parameters.ToArray());
                return result.ToList();
            }
            catch (Exception ex)
            {
                LogHelper.Error(ex);
                return new List<TestCaseDetailModel>();
            }
        }

        /// <summary>
        /// 根据批次ID获取模块执行状态统计
        /// </summary>
        public async Task<List<ModuleStatisticsModel>> GetModuleExecutionStatusByBatchRunId(
            long batchRunId,
            long environmentId)
        {
            // 1. 获取批次关联的模块列表
            var relationList = await GetBatchRunSuitModel(batchRunId);
            if (!relationList.Any())
            {
                return new List<ModuleStatisticsModel>();
            }

            // 2. 提取模块列表
            var modules = relationList
                .Select(r => r.Module)
                .Where(m => !string.IsNullOrEmpty(m))
                .Distinct()
                .ToList();

            if (!modules.Any())
            {
                return new List<ModuleStatisticsModel>();
            }

            // 3. 获取测试用例数据
            var testCaseDetails = await GetTestCaseWithRunHistoryByModules(modules, environmentId);

            // 4. 构建模块到测试员的映射
            var moduleToTesterMap = relationList
                .Where(r => !string.IsNullOrEmpty(r.Module) && !string.IsNullOrEmpty(r.Tester))
                .ToDictionary(r => r.Module, r => r.Tester, StringComparer.OrdinalIgnoreCase);

            // 5. 按模块分组统计
            var statisticsList = new List<ModuleStatisticsModel>();
            var groupedByModule = testCaseDetails
                .GroupBy(item => item.Module ?? string.Empty);

            foreach (var moduleGroup in groupedByModule)
            {
                var moduleItems = moduleGroup.ToList();
                int moduleTotal = moduleItems.Count;
                int passCount = moduleItems.Count(item => item.RunResult == 1);
                int failCount = moduleItems.Count(item => item.RunResult == 2);

                // 计算通过率和完成率
                double passRate = moduleTotal == 0 ? 0 : (double)passCount / moduleTotal * 100;
                double completedRate = moduleTotal == 0 ? 0 : (double)(passCount + failCount) / moduleTotal * 100;

                // 获取测试员
                string tester = moduleToTesterMap.TryGetValue(moduleGroup.Key, out var t) ? t : string.Empty;

                // 构建统计模型
                statisticsList.Add(new ModuleStatisticsModel
                {
                    Module = moduleGroup.Key,
                    Tester = tester,
                    Pass = passCount,
                    Fail = failCount,
                    PassRate = $"{passRate.ToString("0.0")}%",
                    Completed = $"{completedRate.ToString("0.0")}%"
                });
            }

            return statisticsList;
        }

        /// <summary>
        /// 获取失败用例ProblemCategory TOP10统计
        /// </summary>
        public async Task<List<ProblemsResultStatisticsModel>> GetProblemsResultTopTenStatistics(
            long batchRunId,
            long environmentId)
        {
            // 1. 获取批次关联的模块列表
            var relationList = await GetBatchRunSuitModel(batchRunId);
            if (!relationList.Any())
            {
                return new List<ProblemsResultStatisticsModel>();
            }

            // 2. 提取模块列表
            var modules = relationList
                .Select(r => r.Module)
                .Where(m => !string.IsNullOrEmpty(m))
                .Distinct()
                .ToList();

            if (!modules.Any())
            {
                return new List<ProblemsResultStatisticsModel>();
            }

            // 3. 获取测试用例数据
            var testCaseDetails = await GetTestCaseWithRunHistoryByModules(modules, environmentId);

            // 4. 过滤失败用例并按ProblemCategory统计
            var statisticsList = new List<ProblemsResultStatisticsModel>();
            var failedCases = testCaseDetails.Where(item => item.RunResult == 2).ToList();

            if (failedCases.Any())
            {
                var groupedData = failedCases
                    .GroupBy(item => item.ProblemCategory?.Trim() ?? "未分类")
                    .Select(group => new
                    {
                        problemCategory = group.Key,
                        Count = group.Count()
                    })
                    .Where(g => g.problemCategory != "未分类") // 排除未分类的数据
                    .OrderByDescending(g => g.Count)
                    .Take(10)
                    .ToList();

                statisticsList = groupedData.Select(g => new ProblemsResultStatisticsModel
                {
                    ProblemCategory = g.problemCategory,
                    ProblemsStatistic = g.Count,
                }).ToList();
            }

            return statisticsList;
        }

        /// <summary>
        /// 获取模块测试用例统计数据
        /// </summary>
        public async Task<List<ModuleTestCaseStatisticsModel>> GetModuleTestCaseStatistics(
            long? batchRunId,
            long environmentId,
            long? projectId)
        {
            List<string> modules;

            if (batchRunId.HasValue && batchRunId.Value > 0)
            {
                var relationList = await GetBatchRunSuitModel(batchRunId.Value);
                if (relationList.Any())
                {
                    modules = relationList
                        .Select(r => r.Module)
                        .Where(m => !string.IsNullOrEmpty(m))
                        .Distinct()
                        .ToList();
                }
                else
                {
                    modules = new List<string>();
                }

                if (!modules.Any())
                {
                    var batchRunEntity = await this.BaseRepository().FindEntity<BatchRunEntity>(batchRunId.Value);
                    if (batchRunEntity == null || string.IsNullOrEmpty(batchRunEntity.SelectedTestCaseIds))
                    {
                        modules = await GetModulesByProjectIdAsync(projectId);
                    }
                    else
                    {
                        var testCaseIds = batchRunEntity.SelectedTestCaseIds
                            .Split(',', StringSplitOptions.RemoveEmptyEntries)
                            .Select(id => long.TryParse(id.Trim(), out var val) ? val : 0)
                            .Where(id => id > 0)
                            .ToList();

                        if (!testCaseIds.Any())
                        {
                            modules = await GetModulesByProjectIdAsync(projectId);
                        }
                        else
                        {
                            var testCaseList = await this.BaseRepository().FindList<TestCaseEntity>(
                                "SELECT * FROM TestCaseEntity WHERE Id IN (" + string.Join(",", testCaseIds) + ")");

                            modules = testCaseList
                                .Select(tc => tc.Module ?? string.Empty)
                                .Where(m => !string.IsNullOrEmpty(m))
                                .Distinct()
                                .ToList();

                            if (!modules.Any())
                            {
                                modules = await GetModulesByProjectIdAsync(projectId);
                            }
                        }
                    }
                }
            }
            else
            {
                modules = await GetModulesByProjectIdAsync(projectId);
            }

            if (!modules.Any())
            {
                return new List<ModuleTestCaseStatisticsModel>();
            }

            var details = await GetTestCaseWithRunHistoryByModules(modules, environmentId);

            var resultList = new List<ModuleTestCaseStatisticsModel>();
            var grouped = details
                .GroupBy(item => item.Module ?? string.Empty);

            foreach (var moduleGroup in grouped)
            {
                var moduleItems = moduleGroup.ToList();
                int moduleTotalCount = moduleItems.Count;
                int failCount = moduleItems.Count(item => item.RunResult == 2);

                resultList.Add(new ModuleTestCaseStatisticsModel
                {
                    Module = moduleGroup.Key,
                    TotalCount = moduleTotalCount,
                    FailCount = failCount
                });
            }

            return resultList;
        }

        private async Task<List<string>> GetModulesByProjectIdAsync(long? projectId)
        {
            if (!projectId.HasValue || projectId.Value <= 0)
            {
                return new List<string>();
            }

            var sql = $"SELECT DISTINCT Module FROM TestCaseEntity WHERE ProjectId = {projectId.Value} AND ISNULL(Module, '') <> ''";
            var result = await this.BaseRepository().FindList<TestCaseEntity>(sql);
            return result.Select(tc => tc.Module).Where(m => !string.IsNullOrEmpty(m)).Distinct().ToList();
        }

        /// <summary>
        /// 批量获取批次运行统计数据
        /// </summary>
        public async Task<List<BatchRunStatisticsModel>> GetBatchRunStatisticsList(
            List<BatchRunEntity> batchRunList,
            List<BatchRunRelationShipEntity> allRelationList,
            List<TestCaseEntity> allTestCaseList,
            List<TestCaseRunHistoryEntity> allHistoryList)
        {
            var statisticsList = new List<BatchRunStatisticsModel>();

            if (batchRunList == null || !batchRunList.Any())
            {
                return statisticsList;
            }

            var relationGroupByBatchRunId = allRelationList
                .GroupBy(r => r.BatchRunId)
                .ToDictionary(g => g.Key, g => g.ToList());

            var historyGroupByTestCaseAndEnvironment = allHistoryList
                .GroupBy(h => (h.TestCaseId, h.EnvironmentId))
                .ToDictionary(g => g.Key, g => g.OrderByDescending(h => h.BaseCreateTime).First());

            var testCaseRequestResolutionMap = allTestCaseList
                .Where(tc => tc != null && !string.IsNullOrEmpty(tc.Requestresolution))
                .ToDictionary(tc => tc.Id.Value, tc => tc.Requestresolution);

            var testingPhaseService = new TestingPhaseService();
            var allTestingPhases = await testingPhaseService.GetList(new TestingPhaseListParam());
            var testingPhaseMap = allTestingPhases
                .Where(tp => tp != null)
                .ToDictionary(tp => tp.Id.Value, tp => tp.TestingPhaseName);

            foreach (var batchRun in batchRunList)
            {
                if (!batchRun.Id.HasValue)
                {
                    continue;
                }

                if (!relationGroupByBatchRunId.TryGetValue(batchRun.Id.Value, out var relatedRelations) || !relatedRelations.Any())
                {
                    statisticsList.Add(BuildEmptyBatchRunStatistics(batchRun, testingPhaseMap));
                    continue;
                }

                var modules = relatedRelations.Select(r => r.Module ?? "未分类").Distinct().ToList();

                var testCaseIds = allTestCaseList
                    .Where(tc => tc != null && tc.ProjectId == batchRun.ProjectId && modules.Contains(tc.Module ?? "未分类"))
                    .Select(tc => tc.Id.Value)
                    .Distinct()
                    .ToList();

                statisticsList.Add(BuildBatchRunStatistics(batchRun, testCaseIds, historyGroupByTestCaseAndEnvironment, testCaseRequestResolutionMap, testingPhaseMap));
            }

            return statisticsList;
        }

        /// <summary>
        /// 获取批次运行统计数据。统计在数据库侧完成，避免拉取全量用例和运行历史。
        /// </summary>
        public async Task<List<BatchRunStatisticsModel>> GetBatchRunStatisticsList(BatchRunListParam param)
        {
            var sqlParams = new List<DbParameter>();
            var whereBuilder = new StringBuilder("WHERE 1 = 1");

            if (param != null)
            {
                if (param.RunStatus != null)
                {
                    whereBuilder.Append(" AND br.RunStatus = @RunStatus");
                    sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter("@RunStatus", (int)param.RunStatus.Value));
                }
                if (param.ProjectId.HasValue)
                {
                    whereBuilder.Append(" AND br.ProjectId = @ProjectId");
                    sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter("@ProjectId", param.ProjectId.Value));
                }
                if (param.EnvironmentId > 0)
                {
                    whereBuilder.Append(" AND br.EnvironmentId = @EnvironmentId");
                    sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter("@EnvironmentId", param.EnvironmentId));
                }
                if (param.batchRunId > 0)
                {
                    whereBuilder.Append(" AND br.Id = @BatchRunId");
                    sqlParams.Add(new Microsoft.Data.SqlClient.SqlParameter("@BatchRunId", param.batchRunId));
                }
            }

            var sql = $@"
WITH FilteredBatchRuns AS (
    SELECT br.Id,
           br.ProjectId,
           br.ParallelRuntimeEnvironment,
           br.RetentionTime,
           br.EnvironmentId,
           br.TestingPhase,
           br.SiteRepleaseVersion,
           br.RunStatus,
           br.BaseCreateTime
    FROM BatchRunEntity br
    {whereBuilder}
),
RelatedTestCases AS (
    SELECT DISTINCT
           br.Id AS BatchRunId,
           tc.Id AS TestCaseId,
           tc.Requestresolution
    FROM FilteredBatchRuns br
    INNER JOIN BatchRunRelationShipEntity rel ON rel.BatchRunId = br.Id
    INNER JOIN TestCaseEntity tc ON tc.ProjectId = br.ProjectId
        AND ISNULL(tc.Module, N'未分类') = ISNULL(rel.Module, N'未分类')
    WHERE tc.Id IS NOT NULL
),
RankedHistory AS (
    SELECT rtc.BatchRunId,
           rh.TestCaseId,
           rh.RunResult,
           ROW_NUMBER() OVER (
               PARTITION BY rtc.BatchRunId, rh.TestCaseId
               ORDER BY rh.BaseCreateTime DESC
           ) AS RowNum
    FROM RelatedTestCases rtc
    INNER JOIN FilteredBatchRuns br ON br.Id = rtc.BatchRunId
    INNER JOIN TestCaseRunHistoryEntity rh ON rh.TestCaseId = rtc.TestCaseId
        AND rh.EnvironmentId = br.EnvironmentId
        AND rh.IsLockQuery = 1
),
Aggregated AS (
    SELECT rh.BatchRunId,
           COUNT(1) AS TotalCaseCount,
           SUM(CASE WHEN rh.RunResult = 1 THEN 1 ELSE 0 END) AS SuccessCaseCount,
           SUM(CASE WHEN rh.RunResult = 2 THEN 1 ELSE 0 END) AS FailedCaseCount,
           SUM(CASE WHEN ISNULL(rtc.Requestresolution, N'') <> N'' THEN 1 ELSE 0 END) AS RequestResolutionCount
    FROM RankedHistory rh
    INNER JOIN RelatedTestCases rtc ON rtc.BatchRunId = rh.BatchRunId
        AND rtc.TestCaseId = rh.TestCaseId
    WHERE rh.RowNum = 1
    GROUP BY rh.BatchRunId
)
SELECT CAST(br.Id AS nvarchar(50)) AS BatchRunId,
       ISNULL(agg.TotalCaseCount, 0) AS TotalCaseCount,
       ISNULL(agg.SuccessCaseCount, 0) AS SuccessCaseCount,
       ISNULL(agg.FailedCaseCount, 0) AS FailedCaseCount,
       CAST(
           CASE WHEN ISNULL(agg.TotalCaseCount, 0) > 0
                THEN ROUND(CAST(agg.SuccessCaseCount AS decimal(18, 4)) / agg.TotalCaseCount * 100, 2)
                ELSE 0
           END AS decimal(18, 2)
       ) AS SuccessRate,
       ISNULL(br.BaseCreateTime, GETDATE()) AS CreateTime,
       ISNULL(agg.RequestResolutionCount, 0) AS RequestResolutionCount,
       br.ProjectId,
       br.ParallelRuntimeEnvironment,
       br.RetentionTime,
       br.EnvironmentId,
       ISNULL(tp.TestingPhaseName, N'') AS TestingPhase,
       br.SiteRepleaseVersion,
       br.RunStatus
FROM FilteredBatchRuns br
LEFT JOIN Aggregated agg ON agg.BatchRunId = br.Id
LEFT JOIN TestingPhaseEntity tp ON tp.Id = br.TestingPhase
ORDER BY br.BaseCreateTime DESC";

            var result = await this.BaseRepository().FindList<BatchRunStatisticsModel>(sql, sqlParams.ToArray());
            return result.ToList();
        }

        private BatchRunStatisticsModel BuildEmptyBatchRunStatistics(BatchRunEntity batchRun, Dictionary<long, string> testingPhaseMap)
        {
            return new BatchRunStatisticsModel
            {
                BatchRunId = batchRun.Id.ToString(),
                TotalCaseCount = 0,
                SuccessCaseCount = 0,
                FailedCaseCount = 0,
                SuccessRate = 0,
                CreateTime = batchRun.BaseCreateTime ?? DateTime.Now,
                RequestResolutionCount = 0,
                ProjectId = batchRun.ProjectId,
                ParallelRuntimeEnvironment = batchRun.ParallelRuntimeEnvironment,
                RetentionTime = batchRun.RetentionTime,
                EnvironmentId = batchRun.EnvironmentId,
                TestingPhase = testingPhaseMap.TryGetValue(batchRun.TestingPhase, out var phaseName) ? phaseName : string.Empty,
                SiteRepleaseVersion = batchRun.SiteRepleaseVersion,
                RunStatus = (int)batchRun.RunStatus
            };
        }

        private BatchRunStatisticsModel BuildBatchRunStatistics(
            BatchRunEntity batchRun,
            List<long> testCaseIds,
            Dictionary<(long TestCaseId, long EnvironmentId), TestCaseRunHistoryEntity> historyGroupByTestCaseAndEnvironment,
            Dictionary<long, string> testCaseRequestResolutionMap,
            Dictionary<long, string> testingPhaseMap)
        {
            int successCaseCount = 0;
            int failedCaseCount = 0;
            int requestResolutionCount = 0;
            int totalCaseCountWithHistory = 0;

            foreach (var testCaseId in testCaseIds)
            {
                if (historyGroupByTestCaseAndEnvironment.TryGetValue((testCaseId, batchRun.EnvironmentId), out var latestHistory))
                {
                    totalCaseCountWithHistory++;
                    if (latestHistory.RunResult == TestCaseRunResult.Success)
                    {
                        successCaseCount++;
                    }
                    else if (latestHistory.RunResult == TestCaseRunResult.Failure)
                    {
                        failedCaseCount++;
                    }

                    if (testCaseRequestResolutionMap.TryGetValue(testCaseId, out var requestResolution))
                    {
                        requestResolutionCount++;
                    }
                }
            }

            decimal successRate = totalCaseCountWithHistory > 0 ? (decimal)successCaseCount / totalCaseCountWithHistory * 100 : 0;

            return new BatchRunStatisticsModel
            {
                BatchRunId = batchRun.Id.ToString(),
                TotalCaseCount = totalCaseCountWithHistory,
                SuccessCaseCount = successCaseCount,
                FailedCaseCount = failedCaseCount,
                SuccessRate = Math.Round(successRate, 2),
                CreateTime = batchRun.BaseCreateTime ?? DateTime.Now,
                RequestResolutionCount = requestResolutionCount,
                ProjectId = batchRun.ProjectId,
                ParallelRuntimeEnvironment = batchRun.ParallelRuntimeEnvironment,
                RetentionTime = batchRun.RetentionTime,
                EnvironmentId = batchRun.EnvironmentId,
                TestingPhase = testingPhaseMap.TryGetValue(batchRun.TestingPhase, out var testingPhaseName) ? testingPhaseName : string.Empty,
                SiteRepleaseVersion = batchRun.SiteRepleaseVersion,
                RunStatus = (int)batchRun.RunStatus
            };
        }


        /// <summary>
        /// 查询测试用例及关联运行历史
        /// </summary>
        public async Task<List<BatchRunModuleModel>> GetBatchRunSuitModel(
            long BatchRunid)
        {

            var sql = $@"
SELECT distinct t1.BatchRunId as BatchRunId,
    t1.Tester AS Tester,
    t1.Module as Module
FROM BatchRunRelationShipEntity t1
WHERE t1.BatchRunId = ({BatchRunid}) 
";

            var result = await this.BaseRepository().FindList<BatchRunModuleModel>(sql);
            return result.ToList();
        }

        /// <summary>
        /// 查询BatchRunReport详情
        /// </summary>
        public async Task<BatchRunReportModel> GetBatchRunReportDetail(long BatchRunId)
        {
            string sql = $@"SELECT '' as RunTime, t2.TestingPhaseName as TestingPhase
,t3.EnvironmentName as TestingEnvironment
,t3.TargetServerURL as TargetServerURL
,t1.SiteRepleaseVersion as SiteRepleaseVersion
,t1.ParallelRuntimeEnvironment as ParallelRuntimeEnvironment
,t1.RetentionTime as RetentionTime
from 
   [AIMCPPlaywrightV2].[dbo].[BatchRunEntity] t1 
  left join [TestingPhaseEntity] t2 on t1.TestingPhase = t2.id
  left join [dbo].[Environment] t3 on t1.EnvironmentId = t3.id
  where t1.id =({BatchRunId})";

            var result = await this.BaseRepository().FindObject<BatchRunReportModel>(sql);
            return result;
        }

        #endregion

        #region 提交数据
        public async Task SaveForm(TestCaseEntity entity)
        {
            if (entity.Id.IsNullOrZero())
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
            else
            {
                await entity.Modify();
                
                // 获取原始实体进行比较（乐观锁检查 + 步骤修改检测）
                var originalEntity = await this.BaseRepository().FindEntity<TestCaseEntity>(entity.Id.Value);
                if (originalEntity != null)
                {
                    // 乐观锁检查：验证版本号
                // P-Fix-ModifyZeroBaseVersion: BaseEntity.Modify() sets BaseVersion=0,
                // which is NOT a real version number — it means "server-side fresh load".
                // Skipping the check when entity.BaseVersion==0 prevents false-positive
                // "Concurrent modification detected" errors when the DB BaseVersion was
                // incremented by background operations (e.g., UpdateTestStepCompleteFieldAsync).
                if (originalEntity.BaseVersion.HasValue && entity.BaseVersion.HasValue &&
                    entity.BaseVersion.Value > 0 &&
                    originalEntity.BaseVersion.Value != entity.BaseVersion.Value)
                {
                    throw new Exception("Concurrent modification detected: the test case has been modified by another user.");
                }
                    
                    // 检查是否修改了步骤相关字段，如果是，重置 IsWriteBackCompleted
                    if (originalEntity.IsWriteBackCompleted)
                    {
                        bool stepsModified = 
                            originalEntity.TestStepComplete != entity.TestStepComplete ||
                            originalEntity.TestCaseDetail != entity.TestCaseDetail;
                        
                        if (stepsModified)
                        {
                            entity.IsWriteBackCompleted = false;
                            LogHelper.Info($"WriteBackCompleted status cleared for TestCaseId={entity.Id} due to step modification");
                        }
                    }
                }
                
                await this.BaseRepository().Update(entity);
            }
        }
        public async Task SaveForm(List<TestCaseEntity> entityList)
        {
            List<TestCaseEntity> InsertList = new List<TestCaseEntity>();
            List<TestCaseEntity> ModifyList = new List<TestCaseEntity>();
            foreach (var item in entityList)
            {

                if (item.Id.IsNullOrZero())
                {
                    await item.Create();
                    InsertList.Add(item);
                }
                else
                {
                    ModifyList.Add(item);
                }
            }
            if (InsertList.Any())
            {
                await this.BaseRepository().Insert(entityList);
            }
            if (ModifyList.Any())
            {
                await this.BaseRepository().Update(ModifyList);
            }

        }

        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<TestCaseEntity>(idArr);
        }
        private Expression<Func<TestCaseEntity, bool>> ListFilter(TestCaseListParam param)
        {
            var expression = LinqExtensions.True<TestCaseEntity>();
            if (param != null)
            {
                if (!param.SuiteId.IsEmpty())
                {
                    if (param.TestCaseIds == null || !param.TestCaseIds.Any())
                    {
                        // 当SuiteId有值但TestCaseIds为空时，返回空结果
                        expression = expression.And(t => false);
                    }
                    else
                    {
                        // 当SuiteId和TestCaseIds都有值时，正常处理
                        var testCaseIdSet = new HashSet<long>(
                            param.TestCaseIds.Select(id => id.ParseToLong()).Distinct()
                        );
                        expression = expression.And(t => testCaseIdSet.Contains(t.Id.Value));
                    }
                }
                //批量运行testcase时的查询条件
                else if (param.TestCaseIds != null && param.TestCaseIds.Any())
                {

                    var testCaseIdSet = new HashSet<long>(
                        param.TestCaseIds.Select(id => id.ParseToLong()).Distinct()
                    );
                    expression = expression.And(t => testCaseIdSet.Contains(t.Id.Value));
                }
                if (!param.testCaseId.IsEmpty())
                {
                    expression = expression.And(t => t.TestId.Contains(param.testCaseId));
                }
                if (!param.testId.IsEmpty())
                {
                    expression = expression.And(t => t.TestId.Contains(param.testId));
                }
                if (!param.ProjectId.IsEmpty() && param.ProjectId != "0")
                {
                    expression = expression.And(t => t.ProjectId == param.ProjectId.ParseToLong());
                }
                if (param.ProjectIds != null && param.ProjectIds.Any())
                {
                    var projectIdSet = new HashSet<long>(param.ProjectIds.Distinct());
                    expression = expression.And(t => projectIdSet.Contains(t.ProjectId));
                }
                if (!param.TestCaseName.IsEmpty())
                {
                    expression = expression.And(t => t.TestName.Contains(param.TestCaseName));
                }
                // P-Fix-SuiteFullTextSearch (2026-09-15): suite page "Full-text
                // search" previously filtered the CURRENT PAGE rows client-side
                // only (10 rows), so a RunGuid/TestId fragment like "94cd08"
                // that lived on another page showed "No data" even though the
                // backend search works. Server-side OR match across the main
                // text fields; CI collation keeps it case-insensitive.
                if (!param.Keyword.IsEmpty())
                {
                    expression = expression.And(t =>
                        t.TestId.Contains(param.Keyword) ||
                        t.TestName.Contains(param.Keyword) ||
                        t.Module.Contains(param.Keyword) ||
                        t.TestCaseDetail.Contains(param.Keyword));
                }
                if (!param.Module.IsEmpty())
                {
                    expression = expression.And(t => t.Module.Contains(param.Module));
                }
                if (!param.Role.IsEmpty())
                {
                    expression = expression.And(t => t.RoleId.Contains(param.Role));
                }
                if (param.ModuleList != null && param.ModuleList.Any())
                {
                    var moduleSet = new HashSet<string>(param.ModuleList.Distinct());
                    expression = expression.And(t => moduleSet.Contains(t.Module ?? "未分类"));
                }
                if (!param.Priority.IsEmpty())
                {
                    expression = expression.And(t => t.Priority == param.Priority.ParseToInt());
                }
                if (!param.TestDateStart.IsEmpty())
                {
                    expression = expression.And(t => t.BaseCreateTime >= param.TestDateStart);
                }
                if (!param.TestDateEnd.IsEmpty())
                {
                    expression = expression.And(t => t.BaseCreateTime <= param.TestDateEnd);
                }
                if (!param.LibraryId.IsEmpty())
                {
                    expression = expression.And(t => t.LibraryId == param.LibraryId.ParseToLong());
                }
                if (!param.Teststep.IsEmpty())
                {
                    expression = expression.And(t => t.TestCaseDetail.Contains(param.Teststep));
                }
                if (!param.Tag.IsEmpty())
                {
                    expression = expression.And(x => x.Tag.Contains(param.Tag));
                }
                if (param.IsLockQuery)
                {
                    expression = expression.And(x => x.IsLockQuery == true);
                }
                if (!param.IsAutomation.IsEmpty())
                {
                    if (param.IsAutomation.Contains(","))
                    {
                        // 处理多个值的情况，如 "0,1" 或 "1,2"
                        var isAutomationValues = param.IsAutomation.Split(",")
                            .Where(s => !string.IsNullOrEmpty(s))
                            .Select(s => s.ParseToInt())
                            .ToList();
                        expression = expression.And(x => isAutomationValues.Contains(x.IsAutomation));
                    }
                    else
                    {
                        // 处理单个值的情况
                        expression = expression.And(x => x.IsAutomation == param.IsAutomation.ParseToInt());
                    }
                }
                // UI-drift auto-detection (spec: ui-drift-auto-detection):
                // "drifted"/"not_drifted" filter on the drift verdict column.
                // Absent or any other value → no filter (default unchanged).
                if (!param.UiDriftStatus.IsEmpty())
                {
                    var uiDriftExpression = BuildUiDriftStatusExpression(param.UiDriftStatus);
                    if (uiDriftExpression != null)
                    {
                        expression = expression.And(uiDriftExpression);
                    }
                }
                // Versioned-baseline drift triage (spec:
                // versioned-baseline-drift-triage): narrow the drift filter to
                // a specific baseline version. Empty → no filter.
                if (!param.DriftBaselineVersion.IsEmpty())
                {
                    expression = expression.And(t => t.DriftBaselineVersion == param.DriftBaselineVersion);
                }
                // 权限墙双轨处置 (spec: role-permission-handling-and-case-dualization):
                // Library "Role Handling (N)" stat block filter on the
                // role-handling marker. Absent or any other value → no filter
                // (default unchanged).
                if (!param.RoleHandleStatus.IsEmpty())
                {
                    var roleHandleExpression = BuildRoleHandleStatusExpression(param.RoleHandleStatus);
                    if (roleHandleExpression != null)
                    {
                        expression = expression.And(roleHandleExpression);
                    }
                }
            }
            return expression;
        }

        /// <summary>
        /// 权限墙双轨处置: builds the RoleHandleStatus filter expression for the
        /// Library case list (spec: role-permission-handling-and-case-dualization).
        /// Accepted values (case-insensitive):
        ///   "role_wall"/"wall"          → role_wall only
        ///   "role_privileged"/"privileged" → role_privileged only
        ///   "needs_human"               → needs_human only
        ///   "pending"                   → medium-confidence privileged clones
        ///                                 awaiting confirmation (RoleHandleStatus
        ///                                 = 'role_privileged' AND (RoleHandleDetail
        ///                                 IS NULL OR '' OR LIKE '%pending%') —
        ///                                 same rule as the MainTable "待确认"
        ///                                 judgment; confirmed rows are excluded)
        ///   "handled"                   → any non-empty status
        ///   "none"                      → legacy untouched rows (null / '')
        /// Any other value → null (no filter). Internal static for unit tests.
        /// </summary>
        internal static Expression<Func<TestCaseEntity, bool>> BuildRoleHandleStatusExpression(string roleHandleStatus)
        {
            switch ((roleHandleStatus ?? "").Trim().ToLowerInvariant())
            {
                case "role_wall":
                case "wall":
                    return t => t.RoleHandleStatus == "role_wall";
                case "role_privileged":
                case "privileged":
                    return t => t.RoleHandleStatus == "role_privileged";
                case "needs_human":
                    return t => t.RoleHandleStatus == "needs_human";
                case "pending":
                    // LIKE '%pending%' via Contains — case-insensitivity comes
                    // from the SQL Server CI collation, matching the FE
                    // detailLower.includes('pending') judgment.
                    return t => t.RoleHandleStatus == "role_privileged"
                        && (t.RoleHandleDetail == null
                            || t.RoleHandleDetail == ""
                            || t.RoleHandleDetail.Contains("pending"));
                case "handled":
                    return t => t.RoleHandleStatus != null && t.RoleHandleStatus != "";
                case "none":
                    return t => t.RoleHandleStatus == null || t.RoleHandleStatus == "";
                default:
                    return null;
            }
        }

        /// <summary>
        /// UI-drift auto-detection: builds the UiDriftStatus filter expression
        /// shared by the Library (GetTestCasePageList) and Suite
        /// (GetSuiteTestCasePageList) case lists.
        /// Versioned-baseline triage (spec: versioned-baseline-drift-triage)
        /// adds "changed" / "unchanged" / "not_checked"; the legacy "drifted"
        /// value is read as "changed" (both match the changed set).
        ///   "changed"/"drifted" → changed or drifted
        ///   "unchanged"         → unchanged
        ///   "not_checked"       → not_checked / null / empty
        ///   "not_drifted"       → legacy everything-not-drifted (kept for
        ///                         backward compatibility with older FE calls)
        /// Any other value → null (no filter). Internal static for unit tests.
        /// </summary>
        internal static Expression<Func<TestCaseEntity, bool>> BuildUiDriftStatusExpression(string uiDriftStatus)
        {
            switch (uiDriftStatus)
            {
                case "changed":
                case "drifted":
                    return t => t.UiDriftStatus == "changed" || t.UiDriftStatus == "drifted";
                case "unchanged":
                    return t => t.UiDriftStatus == "unchanged";
                case "not_checked":
                    return t => t.UiDriftStatus == null
                        || t.UiDriftStatus == ""
                        || t.UiDriftStatus == "not_checked";
                case "not_drifted":
                    return t => t.UiDriftStatus == null || t.UiDriftStatus != "drifted";
                default:
                    return null;
            }
        }
        /// <summary>
        /// 将TestCaseEntity映射到TestCaseModel
        /// </summary>
        private List<TestCaseModel> MapToTestCaseModel(List<TestCaseEntity> entitys)
        {
            return [.. entitys.Select(entity => new TestCaseModel
            {
                LongId=entity.Id.Value,
                Id = entity.Id.ToString(),
                TestCaseDetail = entity.TestCaseDetail,
                Module = entity.Module,
                Priority = entity.Priority,
                Status = entity.Status,
                ExpectedResult = entity.ExpectedResult,
                ActualResult = entity.ActualResult,
                MD5 = entity.MD5,
                TestName = entity.TestName,
                TestId = entity.TestId,
                ProjectId = entity.ProjectId.ToString(),
                LibraryId = entity.LibraryId.ToString(),
                FileUploadId = entity.FileUploadId.ToString(),
                Role = entity.RoleId,
                IsLockQuery = entity.IsLockQuery,
                Tag = entity.Tag,
                TestPhase = entity.TestPhase,
                Preconditions = entity.Preconditions,
                BaseModifyTime = (DateTime)entity.BaseModifyTime,
                IsAutomation=entity.IsAutomation,
                NewCreate=entity.NewCreate,
                // P5-UiDrift: per-case drift verdict (stamped by the Python
                // precheck write-back) for the suite table badge column.
                UiDriftStatus = entity.UiDriftStatus,
                UiDriftDetail = entity.UiDriftDetail,
                // Versioned-baseline triage: version the verdict targets
                // (Library row tooltip, spec: versioned-baseline-drift-triage).
                DriftBaselineVersion = entity.DriftBaselineVersion,
                // 权限墙双轨处置 (spec: role-permission-handling-and-case-dualization):
                // role-handling marker + evidence for the Library stat block
                // chips and the row tooltip.
                RoleHandleStatus = entity.RoleHandleStatus,
                RoleHandledAt = entity.RoleHandledAt,
                RoleHandleDetail = entity.RoleHandleDetail,
            })];
        }
        #endregion

        #region 变量替换
        /// <summary>
        /// 替换自然语言中的变量占位符
        /// </summary>
        /// <param name="naturalLanguage">自然语言描述</param>
        /// <param name="variables">变量字典</param>
        /// <returns>替换后的自然语言描述</returns>
        /// <remarks>
        /// 功能说明：将自然语言中的变量占位符（如 {variableName}）替换为实际值
        /// 输入：
        /// - naturalLanguage：自然语言描述
        /// - variables：变量字典，包含变量名和值
        /// 输出：
        /// - 替换后的自然语言描述
        /// 场景：
        /// - 生成阶段：替换自然语言中的变量占位符，生成最终的测试步骤描述
        /// </remarks>
        public string ReplaceVariablesInNaturalLanguage(string naturalLanguage, Dictionary<string, string> variables)
        {
            if (string.IsNullOrEmpty(naturalLanguage))
            {
                return naturalLanguage;
            }

            try
            {
                string result = naturalLanguage;
                
                // 步骤1: 先替换内置变量（如 {datetime}, {timestamp}, {guid} 等）
                var builtinManager = BuiltinVariableManager.Instance;
                result = builtinManager.ReplaceBuiltinVariables(result);
                
                // 步骤2: 再替换用户定义的变量
                if (variables != null && variables.Any())
                {
                    foreach (var kvp in variables)
                    {
                        string placeholder = $"{{{kvp.Key}}}";
                        if (result.Contains(placeholder))
                        {
                            result = result.Replace(placeholder, kvp.Value ?? string.Empty);
                        }
                    }
                }
                
                return result;
            }
            catch (Exception ex)
            {
                LogHelper.Error("替换自然语言中的变量占位符失败", ex);
                return naturalLanguage;
            }
        }

        /// <summary>
        /// 替换自然语言中的确定性变量和用户变量，并记录确定性变量的映射
        /// </summary>
        /// <param name="naturalLanguage">自然语言描述</param>
        /// <param name="variables">用户变量字典</param>
        /// <param name="deterministicValueToNameMapping">确定性变量值→变量名的映射（输出参数）</param>
        /// <returns>替换后的自然语言描述</returns>
        /// <remarks>
        /// 功能说明：替换自然语言中的确定性变量和用户变量，并记录确定性变量的映射
        /// 场景：Run From Standard时，需要记录确定性变量的映射，
        ///       以便后续SmartReplace算法将值还原为{变量名}
        /// 
        /// 示例：
        /// - 输入: 创建订单，订单时间: {datetime}
        /// - 替换后: 创建订单，订单时间: 2026-04-24T15:30:45.123
        /// - 映射: 2026-04-24T15:30:45.123 → datetime
        /// </remarks>
        public string ReplaceDeterministicAndUserVariablesInNaturalLanguage(
            string naturalLanguage, 
            Dictionary<string, string> variables,
            Dictionary<string, string> deterministicValueToNameMapping)
        {
            if (string.IsNullOrEmpty(naturalLanguage))
            {
                return naturalLanguage;
            }

            try
            {
                string result = naturalLanguage;
                
                // 步骤1: 替换内置变量，并记录映射
                var builtinManager = BuiltinVariableManager.Instance;
                result = builtinManager.ReplaceDeterministicVariablesAndRecordMapping(result, deterministicValueToNameMapping);
                
                // 步骤2: 替换用户定义的变量
                if (variables != null && variables.Any())
                {
                    foreach (var kvp in variables)
                    {
                        string placeholder = $"{{{kvp.Key}}}";
                        if (result.Contains(placeholder))
                        {
                            result = result.Replace(placeholder, kvp.Value ?? string.Empty);
                        }
                    }
                }
                
                return result;
            }
            catch (Exception ex)
            {
                LogHelper.Error("替换自然语言中的变量占位符（带映射）失败", ex);
                return naturalLanguage;
            }
        }
        
        /// <summary>
        /// 从步骤中提取变量值
        /// </summary>
        /// <param name="steps">测试步骤列表</param>
        /// <returns>变量名和值的字典</returns>
        /// <remarks>
        /// 功能说明：从步骤的 action 和 expectation 中提取 {} 中的变量值
        /// 输入：
        /// - steps：测试步骤列表
        /// 输出：
        /// - 变量名和值的字典
        /// 注意：
        /// - 会跳过内置变量（如 datetime, timestamp, guid 等）
        /// </remarks>
        public List<string> ExtractVariablesFromSteps(List<TestCaseSteps> steps)
        {
            var variables = new List<string>();

            if (steps == null || steps.Count == 0)
            {
                return variables;
            }

            var builtinManager = BuiltinVariableManager.Instance;

            foreach (var step in steps)
            {
                ExtractVariablesFromField(step.action, variables, builtinManager);
                ExtractVariablesFromField(step.expectation, variables, builtinManager);
                ExtractVariablesFromField(step.parameter, variables, builtinManager);
            }

            return variables;
        }

        private void ExtractVariablesFromField(string field, List<string> variables, BuiltinVariableManager builtinManager)
        {
            if (string.IsNullOrEmpty(field))
            {
                return;
            }

            var regex = new System.Text.RegularExpressions.Regex(@"\{([^}]+)\}");
            var matches = regex.Matches(field);

            foreach (System.Text.RegularExpressions.Match match in matches)
            {
                if (match.Groups.Count > 1)
                {
                    var variableValue = match.Groups[1].Value.Trim();

                    if (builtinManager.IsBuiltinVariable(variableValue))
                    {
                        continue;
                    }

                    if (!string.IsNullOrEmpty(variableValue) && !variables.Contains(variableValue))
                    {
                        variables.Add(variableValue);
                    }
                }
            }
        }

        /// <summary>
        /// 从文本中提取变量
        /// </summary>
        /// <param name="text">文本内容</param>
        /// <returns>变量列表</returns>
        /// <remarks>
        /// 功能说明：从文本中提取 {} 中的变量值
        /// 注意：会跳过内置变量（如 datetime, timestamp, guid 等）
        /// </remarks>
        public List<string> ExtractVariablesFromText(string text)
        {
            var variables = new List<string>();
            
            if (string.IsNullOrEmpty(text))
            {
                return variables;
            }
            
            var builtinManager = BuiltinVariableManager.Instance;
            var extractedContents = ExtractBraceContents(text);
            foreach (var content in extractedContents)
            {
                if (builtinManager.IsBuiltinVariable(content))
                {
                    continue;
                }
                
                if (!string.IsNullOrEmpty(content) && !variables.Contains(content))
                {
                    variables.Add(content);
                }
            }
            
            return variables;
        }

        /// <summary>
        /// 递归提取花括号内容，支持嵌套结构
        /// </summary>
        /// <remarks>
        /// 示例：
        /// - "click {btnName}" → ["btnName"]
        /// - "click {project-{datetime}}" → ["project-{datetime}"]
        /// - "create {a-{date}-{guid}}" → ["a-{date}-{guid}"]
        /// - "{{escaped}}" → []（转义花括号仅在 depth==0 时生效）
        /// </remarks>
        public List<string> ExtractBraceContents(string text)
        {
            var results = new List<string>();
            if (string.IsNullOrEmpty(text)) return results;

            int depth = 0;
            int startIndex = -1;

            for (int i = 0; i < text.Length; i++)
            {
                if (text[i] == '{')
                {
                    if (depth == 0 && i + 1 < text.Length && text[i + 1] == '{')
                    {
                        i++;
                        continue;
                    }
                    if (depth == 0) startIndex = i + 1;
                    depth++;
                }
                else if (text[i] == '}')
                {
                    if (depth == 0 && i + 1 < text.Length && text[i + 1] == '}')
                    {
                        i++;
                        continue;
                    }
                    if (depth > 0)
                    {
                        depth--;
                        if (depth == 0 && startIndex >= 0)
                        {
                            var content = text.Substring(startIndex, i - startIndex).Trim();
                            if (!string.IsNullOrEmpty(content))
                            {
                                results.Add(content);
                            }
                            startIndex = -1;
                        }
                    }
                }
            }

            return results;
        }

        /// <summary>
        /// Detect empty or whitespace-only brace placeholders in text
        /// </summary>
        /// <param name="text">Text to scan for empty braces</param>
        /// <returns>List of warning messages for each empty brace detected</returns>
        /// <remarks>
        /// Detects patterns like {} or { } which indicate missing variable names.
        /// Escaped braces {{ }} are ignored.
        /// </remarks>
        public static List<string> DetectEmptyBraces(string text)
        {
            var warnings = new List<string>();
            if (string.IsNullOrEmpty(text)) return warnings;

            int depth = 0;
            int startIndex = -1;

            for (int i = 0; i < text.Length; i++)
            {
                if (text[i] == '{')
                {
                    if (i + 1 < text.Length && text[i + 1] == '{')
                    {
                        i++;
                        continue;
                    }
                    if (depth == 0) startIndex = i + 1;
                    depth++;
                }
                else if (text[i] == '}')
                {
                    if (i + 1 < text.Length && text[i + 1] == '}')
                    {
                        i++;
                        continue;
                    }
                    depth--;
                    if (depth == 0 && startIndex >= 0)
                    {
                        var content = text.Substring(startIndex, i - startIndex).Trim();
                        if (string.IsNullOrEmpty(content))
                        {
                            warnings.Add($"Empty placeholder '{{}}' detected at position {startIndex - 1}");
                        }
                        startIndex = -1;
                    }
                }
            }

            return warnings;
        }

        /// <summary>
        /// 替换脚本中的变量占位符
        /// </summary>
        /// <param name="script">测试脚本</param>
        /// <param name="variables">变量字典</param>
        /// <returns>替换后的测试脚本</returns>
        /// <remarks>
        /// 功能说明：将脚本中的变量占位符（如 {variableName}）替换为实际值
        /// 输入：
        /// - script：测试脚本
        /// - variables：变量字典，包含变量名和值
        /// 输出：
        /// - 替换后的测试脚本
        /// 场景：
        /// - 执行阶段：替换脚本中的变量占位符，生成最终的执行脚本
        /// </remarks>
        public string ReplaceVariablesInScript(string script, Dictionary<string, string> variables)
        {
            if (string.IsNullOrEmpty(script))
            {
                return script;
            }

            try
            {
                string result = script;
                
                // 步骤1: 先替换内置变量（如 {datetime}, {timestamp}, {guid} 等）
                var builtinManager = BuiltinVariableManager.Instance;
                result = builtinManager.ReplaceBuiltinVariables(result);
                
                // 步骤2: 再替换用户定义的变量
                if (variables != null && variables.Any())
                {
                    foreach (var kvp in variables)
                    {
                        string placeholder = $"{{{kvp.Key}}}";
                        if (result.Contains(placeholder))
                        {
                            result = result.Replace(placeholder, kvp.Value ?? string.Empty);
                        }
                    }
                }
                
                return result;
            }
            catch (Exception ex)
            {
                LogHelper.Error("替换脚本中的变量占位符失败", ex);
                return script;
            }
        }




        public string ReplaceActualValuesWithVariableNames(string script, Dictionary<string, string> variables)
        {
            if (string.IsNullOrEmpty(script) || variables == null || !variables.Any())
            {
                return script;
            }

            try
            {
                string result = script;
                // 按变量值长度降序排序，避免短值被长值替换
                var sortedVariables = variables
                    .Where(kv => !string.IsNullOrEmpty(kv.Value))
                    .OrderByDescending(kv => kv.Value.Length);

                foreach (var kvp in sortedVariables)
                {
                    string actualValue = kvp.Value;
                    string variablePlaceholder = $"{{{kvp.Key}}}";
                    
                    // 只替换完全匹配的实际值，避免误替换
                    // 使用正则表达式确保只替换独立的单词或完整的值
                    // 这样可以避免替换到其他单词的一部分
                    string pattern = $@"\b{Regex.Escape(actualValue)}\b";
                    if (Regex.IsMatch(result, pattern))
                    {
                        result = Regex.Replace(result, pattern, variablePlaceholder);
                    }
                }
                return result;
            }
            catch (Exception ex)
            {
                LogHelper.Error("将脚本中的实际值替换为用户变量名失败", ex);
                return script;
            }
        }

        /// <summary>
        /// 获取执行脚本，根据锁定状态选择合适的脚本
        /// </summary>
        /// <param name="runHistory">测试用例运行历史</param>
        /// <returns>执行脚本</returns>
        public async Task<string> GetExecutionScriptAsync(TestCaseRunHistoryEntity runHistory)
        {
            if (runHistory == null)
            {
                return null;
            }

            try
            {
                // 检查是否锁定
                if (runHistory.IsLockQuery)
                {
                    // 如果锁定：使用 LockTestCaseQueryEntity 中的 TestScript 执行
                    LockTestCaseQueryService lockTestCaseQueryService = new LockTestCaseQueryService();
                    var lockTestCases = await lockTestCaseQueryService.GetList(new LockTestCaseQueryListParam() { RunGuid = runHistory.RunGuid });
                    if (lockTestCases != null && lockTestCases.Any())
                    {
                        return lockTestCases.First().TestScript;
                    }
                }

                // 如果未锁定：从 TestCaseRunResultEntity 中获取执行脚本
                TestCaseRunResultService testCaseRunResultService = new TestCaseRunResultService();
                var runResults = await testCaseRunResultService.GetList(new TestCaseRunResultListParam() { RunGuid = runHistory.RunGuid });
                if (runResults != null && runResults.Any())
                {
                    return runResults.First().TestScript;
                }

                return null;
            }
            catch (Exception ex)
            {
                LogHelper.Error("获取执行脚本失败", ex);
                return null; // 出错时返回 null
            }
        }

        /// <summary>
        /// 获取执行脚本（同步版本），根据锁定状态选择合适的脚本
        /// </summary>
        /// <param name="runHistory">测试用例运行历史</param>
        /// <returns>执行脚本</returns>
        public string GetExecutionScript(TestCaseRunHistoryEntity runHistory)
        {
            return Task.Run(() => GetExecutionScriptAsync(runHistory)).GetAwaiter().GetResult();
        }
        #endregion

        private class TestCaseIdResult
        {
            public long TestCaseId { get; set; }
        }
    }
}