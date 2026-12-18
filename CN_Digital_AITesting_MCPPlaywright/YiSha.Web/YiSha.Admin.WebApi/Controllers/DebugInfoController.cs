using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Model.APIInput.DebugInfo;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Web.Code;
using YiSha.Data.EF;
using Microsoft.EntityFrameworkCore;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    public class DebugInfoController : ControllerBase
    {
        private readonly DebugInfoBLL _debugInfoBLL;
        private readonly SuiteBLL _suiteBLL;

        public DebugInfoController(DebugInfoBLL debugInfoBLL, SuiteBLL suiteBLL)
        {
            _debugInfoBLL = debugInfoBLL;
            _suiteBLL = suiteBLL;
        }

        [HttpPost]
        public async Task<TData> SeedTestData(long suiteId)
        {
            TData obj = new TData();
            try
            {
                var entries = new List<DebugInfoEntry>
                {
                    new DebugInfoEntry
                    {
                        Timestamp = DateTime.UtcNow.ToString("O"),
                        TestCaseName = "Test-ResourceAccess-001",
                        StepNo = 2,
                        Category = "Variable",
                        Message = "Variable 'authToken' not resolved: provider case not executed",
                        Detail = "The variable 'authToken' requires output from 'Login' case which was skipped",
                        ExpectedValue = "Bearer token string",
                        ActualValue = "(unresolved)",
                        ProviderTestCaseName = "Login",
                        ProviderStepNo = 1,
                        Suggestion = "Ensure the Login case runs before this case, or set the value manually in Global Variable"
                    },
                    new DebugInfoEntry
                    {
                        Timestamp = DateTime.UtcNow.AddSeconds(-30).ToString("O"),
                        TestCaseName = "Test-ResourceAccess-003",
                        StepNo = 5,
                        Category = "Execution",
                        Message = "MCP tool 'Navigate' failed: timeout after 30s",
                        Detail = "The page did not respond within the timeout period",
                        ExpectedValue = "Page loaded successfully",
                        ActualValue = "Timeout",
                        Suggestion = "Check the target URL is accessible and the page load timeout is appropriate"
                    },
                    new DebugInfoEntry
                    {
                        Timestamp = DateTime.UtcNow.AddSeconds(-60).ToString("O"),
                        TestCaseName = "Test-ResourceAccess-002",
                        StepNo = 1,
                        Category = "Dependency",
                        Message = "In parameter 'sessionId' has no provider",
                        Detail = "Test case 'Test-ResourceAccess-002' requires variable 'sessionId' but no provider case supplies it.",
                        Suggestion = "Add a provider case for variable 'sessionId', or select the provider case for batch run"
                    },
                    new DebugInfoEntry
                    {
                        Timestamp = DateTime.UtcNow.AddSeconds(-90).ToString("O"),
                        Category = "System",
                        Message = "Redis connection timeout",
                        Detail = "Context: Variable pool lookup. Error: Redis connection timeout after 5s",
                        StackTrace = "at YiSha.Cache.RedisCache.Get(String key)\r\nat YiSha.Service.AIMCPPlaywright.VariablePoolService.GetVariable(String key)",
                        Suggestion = "Check the system logs for more details. Contact administrator if the issue persists."
                    }
                };
                await _debugInfoBLL.SaveDebugInfoAsync(suiteId, entries, "regression-test");
                obj.Tag = 1;
                obj.Message = $"Seeded {entries.Count} debug info entries for suite {suiteId}";
            }
            catch (Exception ex)
            {
                obj.Message = ex.Message;
            }
            return obj;
        }

        [HttpGet]
        public async Task<TData<List<DebugInfoEntry>>> GetSuiteDebugInfo(long suiteId, int minSeverity = 2)
        {
            var (maxLevel, isAdmin) = await GetSuiteAuthInfo(suiteId);
            var result = await _debugInfoBLL.GetSuiteDebugInfoAsync(suiteId, maxLevel, isAdmin);
            // Apply severity filter (frontend defaults to Error only, AI analysis passes minSeverity=0)
            result.Data = DebugInfoLevelHelper.FilterBySeverity(result.Data, minSeverity, isAdmin);
            result.Total = result.Data.Count;
            return result;
        }

        [HttpGet]
        public async Task<TData<List<DebugInfoEntry>>> GetTestCaseDebugInfo(long testCaseId, long suiteId, int minSeverity = 2)
        {
            var (maxLevel, isAdmin) = await GetSuiteAuthInfo(suiteId);
            var result = await _debugInfoBLL.GetTestCaseDebugInfoAsync(testCaseId, suiteId, maxLevel, isAdmin);
            result.Data = DebugInfoLevelHelper.FilterBySeverity(result.Data, minSeverity, isAdmin);
            result.Total = result.Data.Count;
            return result;
        }

        [HttpGet]
        public async Task<TData<List<DebugInfoEntry>>> GetRunDebugInfoByGuid(string runGuid)
        {
            return await _debugInfoBLL.GetRunDebugInfoByGuidAsync(runGuid);
        }
   
        [HttpGet]
        public async Task<TData<int>> GetUnreadCount(long suiteId)
        {
            var (maxLevel, isAdmin) = await GetSuiteAuthInfo(suiteId);
            return await _debugInfoBLL.GetUnreadCountAsync(suiteId, maxLevel, isAdmin);
        }

        [HttpPost]
        public async Task<TData> MarkAsRead([FromBody] List<long> entryIds)
        {
            TData obj = new TData();
            await _debugInfoBLL.MarkAsReadAsync(entryIds);
            obj.Tag = 1;
            obj.Message = "Marked as read";
            return obj;
        }

        [HttpPost]
        public async Task<TData> ClearSuiteDebugInfo([FromBody] ClearSuiteDebugInfoInput input)
        {
            TData obj = new TData();
            await _debugInfoBLL.ClearSuiteDebugInfoAsync(input.SuiteId);
            obj.Tag = 1;
            obj.Message = "Cleared";
            return obj;
        }

        [HttpGet]
        public async Task<TData<int>> GetDebugInfoLevel(long suiteId)
        {
            TData<int> obj = new TData<int>();
            var suiteResult = await _suiteBLL.GetEntity(suiteId);
            if (suiteResult.Data != null)
            {
                obj.Data = suiteResult.Data.DebugInfoLevel;
                obj.Tag = 1;
            }
            else
            {
                obj.Message = "Suite not found";
            }
            return obj;
        }

        [HttpPost]
        public async Task<TData> UpdateDebugInfoLevel([FromBody] UpdateDebugInfoLevelInput input)
        {
            TData obj = new TData();
            var suiteResult = await _suiteBLL.GetEntity(input.SuiteId);
            if (suiteResult.Data != null)
            {
                suiteResult.Data.DebugInfoLevel = input.Level;
                var saveResult = await _suiteBLL.SaveForm(suiteResult.Data);
                obj.Tag = saveResult.Tag;
                obj.Message = saveResult.Tag == 1 ? "Level updated" : saveResult.Message;
            }
            else
            {
                obj.Message = "Suite not found";
            }
            return obj;
        }

        [HttpPost]
        public async Task<TData> RunMigration()
        {
            TData obj = new TData();
            try
            {
                var connectionString = GlobalContext.SystemConfig.DBConnectionString;
                var db = new SqlServerDbContext(connectionString);

                var pendingMigrations = await db.Database.GetPendingMigrationsAsync();
                if (pendingMigrations.Any())
                {
                    db.Database.Migrate();
                    obj.Message = $"Applied {pendingMigrations.Count()} migration(s): {string.Join(", ", pendingMigrations)}";
                }
                else
                {
                    obj.Message = "No pending migrations. Applying SQL directly...";

                    var conn = db.Database.GetDbConnection();
                    await conn.OpenAsync();
                    using var cmd = conn.CreateCommand();
                    cmd.CommandText = @"
                        IF NOT EXISTS (SELECT * FROM sys.columns WHERE object_id = OBJECT_ID('SuiteEntity') AND name = 'DebugInfoLevel')
                            ALTER TABLE SuiteEntity ADD DebugInfoLevel INT NOT NULL DEFAULT 5;
                        IF NOT EXISTS (SELECT * FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = 'DebugInfoEntity')
                            CREATE TABLE DebugInfoEntity (
                                Id BIGINT PRIMARY KEY,
                                SuiteId BIGINT NOT NULL,
                                TestCaseId BIGINT NULL,
                                TestCaseName NVARCHAR(500) NULL,
                                StepNo INT NULL,
                                Category INT NOT NULL,
                                Message NVARCHAR(1000) NULL,
                                Detail NVARCHAR(2000) NULL,
                                ExpectedValue NVARCHAR(500) NULL,
                                ActualValue NVARCHAR(500) NULL,
                                ProviderTestCaseName NVARCHAR(500) NULL,
                                ProviderStepNo INT NULL,
                                Suggestion NVARCHAR(1000) NULL,
                                StackTrace NVARCHAR(MAX) NULL,
                                RunGuid NVARCHAR(50) NULL,
                                IsRead BIT NOT NULL DEFAULT 0,
                                BaseCreateTime DATETIME2 NULL,
                                BaseCreatorId BIGINT NULL,
                                BaseVersion INT NULL,
                                BaseModifyTime DATETIME2 NULL,
                                BaseModifierId BIGINT NULL,
                                BaseIsDelete INT NULL DEFAULT 0
                            );
                        IF NOT EXISTS (SELECT * FROM sys.columns WHERE object_id = OBJECT_ID('DebugInfoEntity') AND name = 'Severity')
                            ALTER TABLE DebugInfoEntity ADD Severity INT NOT NULL DEFAULT 2;
                        IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_DebugInfoEntity_SuiteId' AND object_id = OBJECT_ID('DebugInfoEntity'))
                            CREATE INDEX IX_DebugInfoEntity_SuiteId ON DebugInfoEntity(SuiteId);
                        IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_DebugInfoEntity_TestCaseId' AND object_id = OBJECT_ID('DebugInfoEntity'))
                            CREATE INDEX IX_DebugInfoEntity_TestCaseId ON DebugInfoEntity(TestCaseId);
                        IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_DebugInfoEntity_RunGuid' AND object_id = OBJECT_ID('DebugInfoEntity'))
                            CREATE INDEX IX_DebugInfoEntity_RunGuid ON DebugInfoEntity(RunGuid);
                    ";
                    await cmd.ExecuteNonQueryAsync();
                    obj.Message = "SQL applied directly (migration bypassed)";
                } 
                obj.Tag = 1;
            }
            catch (Exception ex)
            {
                obj.Message = ex.Message;
            }
            return obj;
        }

        [HttpPost]
        public TData ClearRouteCache()
        {
            TData obj = new TData();
            try
            {
                RouteCacheManager.ClearCache();
                obj.Tag = 1;
                obj.Message = "Route cache cleared";
            }
            catch (Exception ex)
            {
                obj.Message = ex.Message;
            }
            return obj;
        }

        private async Task<(int maxLevel, bool isAdmin)> GetSuiteAuthInfo(long suiteId)
        {
            bool isAdmin = false;
            int maxLevel = 5;

            var token = HttpContext.Request.Headers["Authorization"].ToString();
            if (!string.IsNullOrEmpty(token) && token.StartsWith("Bearer ", StringComparison.OrdinalIgnoreCase))
            {
                token = token.Substring(7).Trim();
            }
            OperatorInfo user = await Operator.Instance.Current(token);
            if (user != null && user.IsSystem == 1)
            {
                isAdmin = true;
            }

            try
            {
                var suiteResult = await _suiteBLL.GetEntity(suiteId);
                if (suiteResult.Data != null)
                {
                    maxLevel = suiteResult.Data.DebugInfoLevel;
                }
            }
            catch
            {
                maxLevel = 5;
            }

            return (maxLevel, isAdmin);
        }
    }

    public class UpdateDebugInfoLevelInput
    {
        public long SuiteId { get; set; }
        public int Level { get; set; }
    }
}
