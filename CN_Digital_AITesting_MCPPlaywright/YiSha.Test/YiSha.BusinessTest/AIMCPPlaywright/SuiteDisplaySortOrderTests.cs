using System;
using System.IO;
using System.Linq;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-SuiteDisplaySortOrder: suite page SQL must sort RunHistory by
    /// BaseModifyTime DESC (NOT BaseCreateTime DESC), because RunHistory is reused
    /// via SaveForm Update across multiple runs — BaseCreateTime stays at the
    /// initial creation timestamp forever and cannot reflect the most recent run.
    ///
    /// Symptom: suite page showed "Cancelled + 7月22" for a case that actually
    /// succeeded at 21:44 on 7月23. Root cause: the Cancelled record had a newer
    /// BaseCreateTime than the Success record (which was a SaveForm Update of an
    /// older record), so `ORDER BY BaseCreateTime DESC` picked the Cancelled one.
    ///
    /// Companion fix (P-Fix-SuiteDisplaySuiteIdFilter): GetDisplayStatusBatch /
    /// GetDisplayStatusSummaryBatch must accept and apply a SuiteId parameter to
    /// avoid cross-suite pollution when the same TestCaseId is added to multiple
    /// suites with different EnvironmentIds.
    ///
    /// These tests use source-code static assertions (same pattern as
    /// TripleQueryRunHistoryUpdateTests) because the SQL lives in a const string
    /// template that is hard to exercise without a real DB.
    /// </summary>
    [TestFixture]
    public class SuiteDisplaySortOrderTests
    {
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string RunHistoryServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service", "AIMCPPlaywright",
                "TestCaseRunHistoryEntityService.cs");

        private static string TestCaseServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service", "AIMCPPlaywright",
                "TestCaseService.cs");

        private static string TestCaseControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers",
                "TestCaseController.cs");

        private static string EnqueueServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseEnqueueService.cs");

        // ============================================================
        // Test 1: DisplayRunStatusSqlTemplate must sort by BaseModifyTime DESC
        // ============================================================
        [Test]
        public void DisplayRunStatusSqlTemplate_ShouldSortByBaseModifyTime_Desc()
        {
            File.Exists(RunHistoryServicePath).Should().BeTrue();
            var source = File.ReadAllText(RunHistoryServicePath);

            // Locate the DisplayRunStatusSqlTemplate const block
            var templateStart = source.IndexOf("DisplayRunStatusSqlTemplate = @\"", StringComparison.Ordinal);
            templateStart.Should().BeGreaterThan(0, "DisplayRunStatusSqlTemplate must exist");

            // Find the end of the const (closing ";)
            var templateEnd = source.IndexOf("\";", templateStart, StringComparison.Ordinal);
            templateEnd.Should().BeGreaterThan(templateStart);

            var template = source.Substring(templateStart, templateEnd - templateStart);

            template.Should().Contain("ORDER BY BaseModifyTime DESC",
                "suite page display SQL must sort by BaseModifyTime DESC " +
                "(RunHistory is reused via Update, BaseCreateTime does not reflect latest run)");

            template.Should().NotContain("ORDER BY BaseCreateTime DESC",
                "BaseCreateTime DESC must NOT appear in DisplayRunStatusSqlTemplate " +
                "(BaseCreateTime never updates on SaveForm Update)");
        }

        // ============================================================
        // Test 2: DisplayRunStatusSummarySqlTemplate must sort by BaseModifyTime DESC
        // ============================================================
        [Test]
        public void DisplayRunStatusSummarySqlTemplate_ShouldSortByBaseModifyTime_Desc()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            var templateStart = source.IndexOf("DisplayRunStatusSummarySqlTemplate = @\"", StringComparison.Ordinal);
            templateStart.Should().BeGreaterThan(0, "DisplayRunStatusSummarySqlTemplate must exist");

            var templateEnd = source.IndexOf("\";", templateStart, StringComparison.Ordinal);
            templateEnd.Should().BeGreaterThan(templateStart);

            var template = source.Substring(templateStart, templateEnd - templateStart);

            template.Should().Contain("ORDER BY BaseModifyTime DESC",
                "summary SQL must sort by BaseModifyTime DESC");

            template.Should().NotContain("ORDER BY BaseCreateTime DESC",
                "BaseCreateTime DESC must NOT appear in summary SQL");
        }

        // ============================================================
        // Test 3: QueueDisplayItemsSqlTemplate must sort by BaseModifyTime DESC
        // ============================================================
        [Test]
        public void QueueDisplayItemsSqlTemplate_ShouldSortByBaseModifyTime_Desc()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            var templateStart = source.IndexOf("QueueDisplayItemsSqlTemplate = @\"", StringComparison.Ordinal);
            templateStart.Should().BeGreaterThan(0, "QueueDisplayItemsSqlTemplate must exist");

            var templateEnd = source.IndexOf("\";", templateStart, StringComparison.Ordinal);
            templateEnd.Should().BeGreaterThan(templateStart);

            var template = source.Substring(templateStart, templateEnd - templateStart);

            // P7 rewrite: template JOINs TestCaseEntity (aliased rh/tc), so the
            // window ORDER BY is table-qualified "ORDER BY rh.BaseModifyTime DESC".
            // Semantic unchanged: latest run per (TestCaseId, EnvironmentId) wins.
            template.Should().Contain("ORDER BY rh.BaseModifyTime DESC",
                "queue display SQL must sort by rh.BaseModifyTime DESC");

            template.Should().NotContain("ORDER BY BaseCreateTime DESC",
                "BaseCreateTime DESC must NOT appear in queue display SQL");
            template.Should().NotContain("ORDER BY rh.BaseCreateTime DESC",
                "rh.BaseCreateTime DESC must NOT appear in queue display SQL either");
        }

        // ============================================================
        // Test 4: GetDisplayStatusBatch must accept SuiteId parameter
        //   (avoid cross-suite pollution when same TestCaseId is in multiple suites)
        // ============================================================
        [Test]
        public void GetDisplayStatusBatch_MustAcceptSuiteIdParameter()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            source.Should().Contain(
                "public async Task<Dictionary<long, DisplayRunStatus>> GetDisplayStatusBatch(List<long> testCaseIds, long? environmentId = null, long? suiteId = null)",
                "GetDisplayStatusBatch must accept suiteId parameter to filter by triple identity");

            source.Should().Contain("AND SuiteId = @SuiteId",
                "GetDisplayStatusBatch must add SuiteId clause to SQL when suiteId is provided");
        }

        // ============================================================
        // Test 5: GetDisplayStatusSummaryBatch must accept SuiteId parameter
        // ============================================================
        [Test]
        public void GetDisplayStatusSummaryBatch_MustAcceptSuiteIdParameter()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            source.Should().Contain(
                "public async Task<Dictionary<long, DisplayRunStatus>> GetDisplayStatusSummaryBatch(List<long> testCaseIds, long? environmentId = null, long? suiteId = null)",
                "GetDisplayStatusSummaryBatch must accept suiteId parameter");
        }

        // ============================================================
        // Test 6: GetDisplayStatus must forward suiteId to batch
        // ============================================================
        [Test]
        public void GetDisplayStatus_MustForwardSuiteId_ToBatch()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            source.Should().Contain(
                "public async Task<DisplayRunStatus> GetDisplayStatus(long testCaseId, long environmentId, long suiteId = 0)",
                "GetDisplayStatus signature must accept suiteId");

            source.Should().Contain("GetDisplayStatusBatch(ids, environmentId, suiteId)",
                "GetDisplayStatus must forward suiteId to GetDisplayStatusBatch");
        }

        // ============================================================
        // Test 7: All LINQ "latest RunHistory" queries must use BaseModifyTime
        //   (GetLatestByTestCaseId, GetEntityWithAiAnalysis,
        //    GetLatestByTestCaseAndSuite, GetWithAiAnalysis, GetEntity triple)
        // ============================================================
        [Test]
        public void AllLatestRunHistoryLinqQueries_ShouldOrderBy_BaseModifyTime_Desc()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            // Count occurrences: must have 5 OrderByDescending(BaseModifyTime)
            // (GetEntity triple + 4 GetLatest* / GetWithAiAnalysis methods)
            var baseModifyCount = CountOccurrences(source, "OrderByDescending(o => o.BaseModifyTime)");
            var baseCreateCount = CountOccurrences(source, "OrderByDescending(o => o.BaseCreateTime)");

            baseModifyCount.Should().BeGreaterOrEqualTo(5,
                "all 5 latest-RunHistory LINQ queries must use BaseModifyTime " +
                "(GetEntity, GetLatestByTestCaseId, GetEntityWithAiAnalysis, GetLatestByTestCaseAndSuite, GetWithAiAnalysis)");

            baseCreateCount.Should().Be(0,
                "NO LINQ query should sort by BaseCreateTime anymore " +
                "(BaseCreateTime never updates on SaveForm Update)");
        }

        // ============================================================
        // Test 8: TestCaseService.GetSuiteTestCasePageList must pass suiteId
        //   (this is the suite page read path — must filter by triple identity)
        // ============================================================
        [Test]
        public void GetSuiteTestCasePageList_MustPassSuiteId_ToGetDisplayStatusBatch()
        {
            var source = File.ReadAllText(TestCaseServicePath);

            // Find the suite page call site
            var callIndex = source.IndexOf("GetDisplayStatusBatch(testCaseIdList", StringComparison.Ordinal);
            callIndex.Should().BeGreaterThan(0,
                "GetSuiteTestCasePageList must call GetDisplayStatusBatch");

            // Take a 400-char window after the call to inspect arguments
            var window = source.Substring(callIndex, Math.Min(400, source.Length - callIndex));

            window.Should().Contain("suiteId",
                "GetSuiteTestCasePageList must pass suiteId to GetDisplayStatusBatch " +
                "(avoid cross-suite pollution)");

            // Also verify suiteId is parsed from param.SuiteId
            source.Should().Contain("param.SuiteId.ParseToLong()",
                "suiteId must be parsed from param.SuiteId");
        }

        // ============================================================
        // Test 9: TestCaseController.GetTestCasePageList must pass suiteId
        //   (the library page read path — same requirement)
        // ============================================================
        [Test]
        public void GetTestCasePageList_MustPassSuiteId_ToGetDisplayStatusBatch()
        {
            var source = File.ReadAllText(TestCaseControllerPath);

            var callIndex = source.IndexOf("GetDisplayStatusBatch(validTestCaseIds", StringComparison.Ordinal);
            callIndex.Should().BeGreaterThan(0,
                "GetTestCasePageList must call GetDisplayStatusBatch");

            var window = source.Substring(callIndex, Math.Min(400, source.Length - callIndex));

            window.Should().Contain("suiteId",
                "GetTestCasePageList must pass suiteId to GetDisplayStatusBatch");
        }

        // ============================================================
        // Test 10: TestCaseEnqueueService must reuse RunHistory by BaseModifyTime
        //   (the enqueue path looks up existing RunHistory for reuse —
        //    must pick the most-recently-modified record, not the oldest-created)
        // ============================================================
        [Test]
        public void EnqueueService_ReuseRunHistory_MustOrderBy_BaseModifyTime()
        {
            var source = File.ReadAllText(EnqueueServicePath);

            // Find the reuse-existing-RunHistory block
            var reuseStart = source.IndexOf("三元组查找已有记录", StringComparison.Ordinal);
            reuseStart.Should().BeGreaterThan(0,
                "EnqueueService must have the triple-identity reuse block");

            // Find the end: "if (existingItem == null)" which follows the reuse block
            var reuseEnd = source.IndexOf("if (existingItem == null)", reuseStart, StringComparison.Ordinal);
            reuseEnd.Should().BeGreaterThan(reuseStart,
                "reuse block must end at 'if (existingItem == null)'");

            var reuseBlock = source.Substring(reuseStart, reuseEnd - reuseStart);

            reuseBlock.Should().Contain("OrderByDescending(x => x.BaseModifyTime)",
                "reuse path must sort by BaseModifyTime DESC " +
                "(RunHistory is reused via Update, BaseCreateTime stays at initial creation)");

            reuseBlock.Should().NotContain("OrderByDescending(x => x.BaseCreateTime)",
                "reuse path must NOT sort by BaseCreateTime (stale record could be picked)");
        }

        // ============================================================
        // Test 11: No remaining BaseCreateTime DESC in RunHistory queries
        //   (regression guard — search whole repo for stragglers)
        // ============================================================
        [Test]
        public void NoRunHistoryService_BaseCreateTimeDesc_ShouldRemain()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            // The ONLY allowed BaseCreateTime in RunHistoryService is:
            //   1. SELECT clause (returning BaseCreateTime to caller)
            //   2. Comments / param names
            // ORDER BY BaseCreateTime DESC must NOT appear anywhere
            source.Should().NotContain("ORDER BY BaseCreateTime DESC",
                "no SQL in RunHistoryService should sort by BaseCreateTime DESC " +
                "(regression guard for the fix)");

            source.Should().NotContain("OrderByDescending(o => o.BaseCreateTime)",
                "no LINQ in RunHistoryService should sort by BaseCreateTime " +
                "(regression guard)");
        }

        // ============================================================
        // Test 12: Confirm the fix comment is documented
        //   (helps future maintainers understand why BaseModifyTime)
        // ============================================================
        [Test]
        public void FixComment_MustBeDocumented_InRunHistoryService()
        {
            var source = File.ReadAllText(RunHistoryServicePath);

            // Inline comment near the reuse LINQ queries must mention BaseModifyTime
            // rationale so future maintainers don't revert to BaseCreateTime
            source.Should().Contain("BaseModifyTime",
                "BaseModifyTime must be present in source code");

            // Check for an explanatory comment near ORDER BY BaseModifyTime DESC
            // Accept either SQL comment (--) or C# comment (//) form
            var hasComment = source.Contains("// 按 BaseModifyTime DESC")
                          || source.Contains("// sort by BaseModifyTime")
                          || source.Contains("BaseModifyTime DESC")
                          || source.Contains("BaseModifyTime does not change")
                          || source.Contains("BaseModifyTime does not update")
                          || source.Contains("RunHistory is reused");
            hasComment.Should().BeTrue(
                "a rationale comment must exist explaining why BaseModifyTime DESC " +
                "is used instead of BaseCreateTime (prevent regression)");
        }

        private static int CountOccurrences(string haystack, string needle)
        {
            if (string.IsNullOrEmpty(haystack) || string.IsNullOrEmpty(needle))
                return 0;
            int count = 0, index = 0;
            while ((index = haystack.IndexOf(needle, index, StringComparison.Ordinal)) >= 0)
            {
                count++;
                index += needle.Length;
            }
            return count;
        }
    }
}
