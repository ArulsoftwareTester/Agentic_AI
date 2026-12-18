using System;
using System.IO;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-SuiteFullTextSearch (2026-09-15): the suite page "Full-text search"
    /// box must be a SERVER-SIDE query, not a client-side filter over the
    /// current page's 10 rows.
    ///
    /// Root cause of the reported bug (user searched "94cd08" on /suite and got
    /// "No data"): the route renders Site.tsx whose search box only filtered
    /// the already-loaded page rows client-side; the target case
    /// (TC-REFERENCE_LIBRARY_CR_94CD08) lives on another page. The backend
    /// search itself was verified working (keyword=94cd08 → Total=1).
    ///
    /// Fix contract:
    ///   1. TestCaseListParam exposes a Keyword field.
    ///   2. TestCaseService.ListFilter OR-matches Keyword across
    ///      TestId / TestName / Module / TestCaseDetail.
    ///
    /// Source-scan tests (same pattern as RunResultSuiteFilterConsistencyTests)
    /// because the service hits a real DB via RepositoryFactory.
    /// </summary>
    [TestFixture]
    public class SuiteFullTextSearchTests
    {
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string ParamPath =>
            Path.Combine(RepoRoot, "YiSha.Entity", "YiSha.Model",
                "Param", "AIMCPPlaywright", "TestCaseParam.cs");

        private static string ServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service",
                "AIMCPPlaywright", "TestCaseService.cs");

        [Test]
        public void TestCaseListParam_Must_Expose_Keyword()
        {
            File.Exists(ParamPath).Should().BeTrue();
            var source = File.ReadAllText(ParamPath);
            source.Should().Contain("public string Keyword { get; set; }",
                "the suite page full-text search needs a server-side Keyword param");
        }

        [Test]
        public void ListFilter_Must_OrMatch_Keyword_Across_Text_Fields()
        {
            File.Exists(ServicePath).Should().BeTrue();
            var source = File.ReadAllText(ServicePath);
            source.Should().Contain("param.Keyword.IsEmpty()",
                "ListFilter must apply the Keyword filter when present");
            source.Should().Contain("t.TestId.Contains(param.Keyword)",
                "Keyword must match TestId (the searched fragment, e.g. 94cd08, is a TestId suffix)");
            source.Should().Contain("t.TestName.Contains(param.Keyword)",
                "Keyword must match TestName");
            source.Should().Contain("t.Module.Contains(param.Keyword)",
                "Keyword must match Module");
            source.Should().Contain("t.TestCaseDetail.Contains(param.Keyword)",
                "Keyword must match TestCaseDetail");
        }

        [Test]
        public void ListFilter_Keyword_Branch_Must_Be_Or_Group()
        {
            // The four Contains must be joined by || (full-text semantics), not
            // && (which would require ALL fields to contain the keyword).
            var lines = File.ReadAllLines(ServicePath);
            int start = Array.FindIndex(lines, l => l.Contains("param.Keyword.IsEmpty()"));
            start.Should().BeGreaterOrEqualTo(0, "Keyword branch must exist in ListFilter");
            var body = string.Join(Environment.NewLine, lines, start, Math.Min(12, lines.Length - start));
            body.Should().Contain("||",
                "the Keyword filter is a full-text OR match across fields");
        }
    }
}
