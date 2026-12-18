using System;
using System.IO;
using System.Linq;
using System.Reflection;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P7 (autojob-and-queue-redesign/spec.md v1.1.2):
    /// Tests for Suite batch progress visualization.
    ///
    /// Two layers:
    ///   1. Static-source assertions for SQL templates in
    ///      TestCaseRunHistoryEntityService (GROUP BY RunStatus,RunResult;
    ///      Running-first sort).
    ///   2. Reflection-based unit test for SuiteBatchProgressService
    ///      .ComputeDurationSeconds (pure logic, no DB).
    ///   3. Static-source assertions for the aggregation switch mapping
    ///      (RunStatus/RunResult → Pass/Fail/Blocked/Cancelled).
    ///
    /// DB-dependent methods (GetSuiteBatchProgressAsync, GetSuiteBatchCasesAsync)
    /// are NOT exercised here — they require a live SQL Server. Static assertions
    /// guard the SQL shape and aggregation mapping against regression.
    /// </summary>
    [TestFixture]
    public class SuiteBatchProgressServiceTests
    {
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string RunHistoryServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service", "AIMCPPlaywright",
                "TestCaseRunHistoryEntityService.cs");

        private static string ProgressServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "SuiteBatchProgressService.cs");

        private static string SuiteControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "SuiteController.cs");

        // ============================================================
        // Test 1: SuiteBatchProgressSqlTemplate must GROUP BY (RunStatus, RunResult)
        //   and filter BaseIsDelete=0, SuiteId=@SuiteId
        // ============================================================
        [Test]
        public void SuiteBatchProgressSqlTemplate_MustGroupBy_RunStatus_RunResult()
        {
            File.Exists(RunHistoryServicePath).Should().BeTrue();
            var source = File.ReadAllText(RunHistoryServicePath);

            source.Should().Contain("SuiteBatchProgressSqlTemplate = @\"",
                "P7 aggregate SQL template must exist");

            var templateStart = source.IndexOf("SuiteBatchProgressSqlTemplate = @\"", StringComparison.Ordinal);
            var templateEnd = source.IndexOf("\";", templateStart, StringComparison.Ordinal);
            templateEnd.Should().BeGreaterThan(templateStart);
            var template = source.Substring(templateStart, templateEnd - templateStart);

            template.Should().Contain("GROUP BY RunStatus, RunResult",
                "aggregate SQL must group by (RunStatus, RunResult) to produce pass/fail/blocked counts");
            template.Should().Contain("WHERE SuiteId = @SuiteId",
                "aggregate SQL must filter by SuiteId");
            template.Should().Contain("BaseIsDelete = 0",
                "aggregate SQL must exclude soft-deleted rows");
            template.Should().Contain("COUNT(*) AS Cnt",
                "aggregate SQL must return count column named Cnt");
        }

        // ============================================================
        // Test 2: SuiteBatchCasesSqlTemplate must sort Running-first
        //   (CASE RunStatus WHEN 2 THEN 0 ... END)
        // ============================================================
        [Test]
        public void SuiteBatchCasesSqlTemplate_MustSort_RunningFirst()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            source.Should().Contain("SuiteBatchCasesSqlTemplate = @\"",
                "P7 per-case SQL template must exist");

            var templateStart = source.IndexOf("SuiteBatchCasesSqlTemplate = @\"", StringComparison.Ordinal);
            var templateEnd = source.IndexOf("\";", templateStart, StringComparison.Ordinal);
            var template = source.Substring(templateStart, templateEnd - templateStart);

            // Running-first sort: CASE RunStatus WHEN 2 THEN 0
            template.Should().Contain("CASE rh.RunStatus");
            template.Should().Contain("WHEN 2 THEN 0",
                "Running (RunStatus=2) must sort first (priority 0)");
            template.Should().Contain("WHEN 1 THEN 1",
                "NoStart (RunStatus=1) must sort second (priority 1)");
            template.Should().Contain("WHEN 4 THEN 2",
                "Deferred (RunStatus=4) must sort third (priority 2)");
            template.Should().Contain("WHEN 3 THEN 3",
                "Finished (RunStatus=3) must sort fourth (priority 3)");

            // Must include TOP 500 to bound result size
            template.Should().Contain("TOP 500",
                "per-case SQL must limit to TOP 500 to bound payload size");
        }

        // ============================================================
        // Test 3: QueueDisplayItemsSqlTemplate must include Finished=3
        //   (P7: include Finished for pass/fail counts in queue view)
        // ============================================================
        [Test]
        public void QueueDisplayItemsSqlTemplate_MustInclude_Finished_Status()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            source.Should().Contain("QueueDisplayItemsSqlTemplate = @\"",
                "QueueDisplayItems SQL template must exist");

            var templateStart = source.IndexOf("QueueDisplayItemsSqlTemplate = @\"", StringComparison.Ordinal);
            var templateEnd = source.IndexOf("\";", templateStart, StringComparison.Ordinal);
            var template = source.Substring(templateStart, templateEnd - templateStart);

            template.Should().Contain("RunStatus IN (1, 2, 3, 4)",
                "queue display must include Finished=3 (P7: for pass/fail counts), not just (1,2,4)");
        }

        // ============================================================
        // Test 4: TestCaseRunHistoryEntityService must expose
        //   GetSuiteBatchProgressAsync + GetSuiteBatchCasesAsync methods
        // ============================================================
        [Test]
        public void RunHistoryService_MustExpose_SuiteBatch_QueryMethods()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            source.Should().Contain(
                "public async Task<List<SuiteBatchProgressAggregate>> GetSuiteBatchProgressAsync(long suiteId)",
                "RunHistoryService must expose GetSuiteBatchProgressAsync(suiteId)");

            source.Should().Contain(
                "public async Task<List<SuiteBatchCaseItem>> GetSuiteBatchCasesAsync(long suiteId)",
                "RunHistoryService must expose GetSuiteBatchCasesAsync(suiteId)");

            // Inner DTO classes must exist
            source.Should().Contain("public class SuiteBatchProgressAggregate",
                "SuiteBatchProgressAggregate DTO must be defined");
            source.Should().Contain("public class SuiteBatchCaseItem",
                "SuiteBatchCaseItem DTO must be defined");
        }

        // ============================================================
        // Test 5: SuiteBatchProgressService aggregation mapping
        //   (RunStatus/RunResult → Pass/Fail/Blocked/Cancelled/etc.)
        //   verified via static-source assertions
        // ============================================================
        [Test]
        public void ProgressService_AggregationSwitch_MustMap_AllStatuses()
        {
            File.Exists(ProgressServicePath).Should().BeTrue();
            var source = File.ReadAllText(ProgressServicePath);

            // Outer switch on RunStatus
            source.Should().Contain("case 0: payload.NoRun += agg.Cnt",
                "RunStatus=0 (NoRun) must map to NoRun counter");
            source.Should().Contain("case 1: payload.NoStart += agg.Cnt",
                "RunStatus=1 (NoStart) must map to NoStart counter");
            source.Should().Contain("case 2: payload.Running += agg.Cnt",
                "RunStatus=2 (Running) must map to Running counter");
            source.Should().Contain("case 4: payload.Deferred += agg.Cnt",
                "RunStatus=4 (Deferred) must map to Deferred counter");
            source.Should().Contain("case 5: payload.Recording += agg.Cnt",
                "RunStatus=5 (Recording) must map to Recording counter");

            // Inner switch on RunResult for Finished (RunStatus=3)
            source.Should().Contain("case 1: payload.Pass += agg.Cnt",
                "Finished + RunResult=1 (Success) must map to Pass counter");
            source.Should().Contain("case 2: payload.Fail += agg.Cnt",
                "Finished + RunResult=2 (Failure) must map to Fail counter");
            source.Should().Contain("case 3: payload.Cancelled += agg.Cnt",
                "Finished + RunResult=3 (Cancelled) must map to Cancelled counter");
            source.Should().Contain("case 4: payload.Blocked += agg.Cnt",
                "Finished + RunResult=4 (Blocked) must map to Blocked counter");
            source.Should().Contain("default: payload.Fail += agg.Cnt",
                "unknown RunResult for Finished must default to Fail (fail-safe)");

            // Completed = Pass + Fail + Blocked + Cancelled
            source.Should().Contain("payload.Completed = payload.Pass + payload.Fail + payload.Blocked + payload.Cancelled",
                "Completed must equal Pass+Fail+Blocked+Cancelled");
        }

        // ============================================================
        // Test 6: SuiteBatchProgressPayload must expose all aggregate fields
        //   (Total, NoRun, NoStart, Running, Deferred, Recording,
        //    Pass, Fail, Blocked, Cancelled, Completed, Cases)
        // ============================================================
        [Test]
        public void ProgressPayload_MustExpose_AllAggregateFields()
        {
            var source = File.ReadAllText(ProgressServicePath);

            source.Should().Contain("public class SuiteBatchProgressPayload");

            var classStart = source.IndexOf("public class SuiteBatchProgressPayload", StringComparison.Ordinal);
            var classEnd = source.IndexOf("public class", classStart + 50, StringComparison.Ordinal);
            classEnd.Should().BeGreaterThan(classStart, "must find end of SuiteBatchProgressPayload class");
            var classBody = source.Substring(classStart, classEnd - classStart);

            var intFields = new[] { "Total", "NoRun", "NoStart", "Running", "Deferred",
                                     "Recording", "Pass", "Fail", "Blocked", "Cancelled", "Completed" };
            foreach (var field in intFields)
            {
                classBody.Should().Contain($"public int {field}",
                    $"SuiteBatchProgressPayload must expose {field} int field");
            }
            // Non-int fields
            classBody.Should().Contain("public DateTime LastRefreshedAt",
                "SuiteBatchProgressPayload must expose LastRefreshedAt DateTime field");
            classBody.Should().Contain("public List<SuiteBatchCaseDto> Cases",
                "SuiteBatchProgressPayload must expose Cases list field");
            classBody.Should().Contain("public long SuiteId",
                "SuiteBatchProgressPayload must expose SuiteId long field");
        }

        // ============================================================
        // Test 7: ComputeDurationSeconds pure-logic test (via reflection)
        //   - null start → null
        //   - start only (no end) → elapsed since UtcNow (within tolerance)
        //   - start + end → exact diff
        // ============================================================
        [Test]
        public void ComputeDurationSeconds_NullStart_ReturnsNull()
        {
            var result = InvokeComputeDurationSeconds(null, null);
            result.Should().BeNull("null StartRunTime must yield null duration");
        }

        [Test]
        public void ComputeDurationSeconds_StartOnly_UsesUtcNowAsEnd()
        {
            var start = DateTime.UtcNow.AddSeconds(-30);

            var result = InvokeComputeDurationSeconds(start, null);
            result.Should().NotBeNull();
            // Allow ±5s tolerance for test execution time
            result.Value.Should().BeInRange(25, 40,
                "start-only duration should be ~30s (now - start)");
        }

        [Test]
        public void ComputeDurationSeconds_StartAndEnd_ReturnsExactDiff()
        {
            var start = new DateTime(2026, 1, 1, 10, 0, 0, DateTimeKind.Utc);
            var end = new DateTime(2026, 1, 1, 10, 5, 30, DateTimeKind.Utc);

            var result = InvokeComputeDurationSeconds(start, end);
            result.Should().Be(330,
                "start=10:00:00 + end=10:05:30 must yield exactly 330 seconds");
        }

        private static int? InvokeComputeDurationSeconds(DateTime? start, DateTime? end)
        {
            var method = typeof(SuiteBatchProgressService).GetMethod(
                "ComputeDurationSeconds",
                BindingFlags.NonPublic | BindingFlags.Static);
            method.Should().NotBeNull("ComputeDurationSeconds private static method must exist");

            return (int?)method.Invoke(null, new object[] { start, end });
        }

        // ============================================================
        // Test 8: SuiteController must expose GetSuiteBatchProgress endpoint
        // ============================================================
        [Test]
        public void SuiteController_MustExpose_GetSuiteBatchProgress_Endpoint()
        {
            File.Exists(SuiteControllerPath).Should().BeTrue();
            var source = File.ReadAllText(SuiteControllerPath);

            source.Should().Contain(
                "public async Task<TData<SuiteBatchProgressPayload>> GetSuiteBatchProgress(long suiteId)",
                "SuiteController must expose GetSuiteBatchProgress endpoint returning SuiteBatchProgressPayload");

            source.Should().Contain("SuiteBatchProgressService",
                "endpoint must delegate to SuiteBatchProgressService");

            // Must guard against invalid suiteId
            source.Should().Contain("if (suiteId <= 0)",
                "endpoint must reject suiteId <= 0");
        }
    }
}
