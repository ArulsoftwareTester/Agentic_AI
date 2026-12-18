using System;
using System.IO;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-RunResultSuiteFilter (2026-09-01): the RunResult pre-query in
    /// GetSuiteTestCasePageList must filter by EnvironmentId AND SuiteId, matching
    /// the Status pre-query in the same method and GetDisplayStatusSummaryBatch
    /// (which backs the TopHead Pass/Fail stat blocks).
    ///
    /// Root cause of the reported bug ("clicking the Fail block on the suite page
    /// shows numbers that don't match the TopHead stats"): the RunResult pre-query
    /// had no SuiteId filter while the TopHead stats did. When batch triggers
    /// created RunHistory rows with SuiteId=0 (script omitted it), the TopHead
    /// stats counted only rows with the correct SuiteId (Fail=61) but the click
    /// filter returned every latest-row fail regardless of suite (549 rows) —
    /// the two surfaces used different "latest row" definitions.
    ///
    /// Source-scan tests (same pattern as LastStepTimeOverwriteTests) because the
    /// service hits a real DB via RepositoryFactory.
    /// </summary>
    [TestFixture]
    public class RunResultSuiteFilterConsistencyTests
    {
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string ServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service",
                "AIMCPPlaywright", "TestCaseService.cs");

        private const string RunResultBlockSignature =
            "if (!string.IsNullOrEmpty(param.RunResult)";

        private const string StatusBlockSignature =
            "if (!string.IsNullOrEmpty(param.Status))";

        /// <summary>
        /// Extracts the body of a method/branch starting at the line containing
        /// the signature, up to the next top-level branch or method.
        /// </summary>
        private static string ExtractBlock(string source, string signature, int maxLines = 90)
        {
            var lines = source.Split(new[] { Environment.NewLine }, StringSplitOptions.None);
            int start = Array.FindIndex(lines, l => l.Contains(signature));
            start.Should().BeGreaterOrEqualTo(0, $"signature '{signature}' must exist in source");
            var body = string.Join(Environment.NewLine, lines, start, Math.Min(maxLines, lines.Length - start));
            return body;
        }

        [Test]
        public void RunResult_PreQuery_Must_Filter_By_SuiteId()
        {
            File.Exists(ServicePath).Should().BeTrue();
            var body = ExtractBlock(File.ReadAllText(ServicePath), RunResultBlockSignature);

            body.Should().Contain("AND SuiteId = @SuiteId",
                "the RunResult pre-query must filter by SuiteId so the click-to-filter " +
                "result set matches the TopHead stats (GetDisplayStatusSummaryBatch), " +
                "which also filters by SuiteId. Evidence 2026-09-01: TopHead Fail=61 " +
                "vs click filter 549 rows because 597 RunHistory rows had SuiteId=0");
        }

        [Test]
        public void RunResult_PreQuery_Must_Filter_By_EnvironmentId()
        {
            var body = ExtractBlock(File.ReadAllText(ServicePath), RunResultBlockSignature);

            body.Should().Contain("AND EnvironmentId = @EnvId",
                "the RunResult pre-query must keep the EnvironmentId filter");
        }

        [Test]
        public void RunResult_PreQuery_And_Status_PreQuery_Must_Use_Same_Clauses()
        {
            var source = File.ReadAllText(ServicePath);
            var runResultBody = ExtractBlock(source, RunResultBlockSignature);
            var statusBody = ExtractBlock(source, StatusBlockSignature);

            // Both pre-queries must filter by the same dimensions (Env + Suite)
            runResultBody.Should().Contain("AND EnvironmentId = @EnvId");
            runResultBody.Should().Contain("AND SuiteId = @SuiteId");
            statusBody.Should().Contain("AND EnvironmentId = @EnvId");
            statusBody.Should().Contain("AND SuiteId = @SuiteId",
                "consistency contract: both pre-queries in GetSuiteTestCasePageList " +
                "select the 'latest row' with identical WHERE dimensions");
        }
    }
}
