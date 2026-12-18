using System;
using System.IO;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: single-owner-session-lifecycle/spec.md Change 5
    ///
    /// Test strategy:
    ///   - Source-contract tests assert that RunGuid is stable across reuses
    ///     of an existing RunHistory record (UpdateExistingRunHistoryAsync must
    ///     NOT regenerate RunGuid), while CreateNewRunHistoryAsync still
    ///     generates a fresh RunGuid for new RunHistory records.
    ///   - Tests verify LastStepTime is reset to null on reuse (Change 3 field).
    /// </summary>
    [TestFixture]
    public class RunGuidStabilityTests
    {
        /// <summary>
        /// UpdateExistingRunHistoryAsync MUST NOT regenerate RunGuid.
        /// RunGuid remains stable for the lifetime of a RunHistory record so that
        /// Python session_pool[runGuid] key stays consistent across re-runs.
        /// </summary>
        [Test]
        public void UpdateExistingRunHistoryAsync_PreservesRunGuid()
        {
            string sourcePath = ResolveTestCaseEnqueueServicePath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"TestCaseEnqueueService.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);
            string methodBody = ExtractUpdateExistingRunHistoryMethodBody(source);

            methodBody.Should().NotContain("item.RunGuid = Guid.NewGuid()",
                "Spec: single-owner-session-lifecycle/spec.md Change 5 — " +
                "UpdateExistingRunHistoryAsync MUST NOT regenerate RunGuid. " +
                "Python session_pool[runGuid] is keyed by RunGuid; regenerating it " +
                "creates a mismatch where the new runGuid's session hasn't been " +
                "created yet while the old runGuid's session may still be in the pool.");
        }

        /// <summary>
        /// CreateNewRunHistoryAsync MUST generate a new RunGuid for new RunHistory records.
        /// This is the only place RunGuid should be generated.
        /// </summary>
        [Test]
        public void CreateNewRunHistoryAsync_GeneratesNewRunGuid()
        {
            string sourcePath = ResolveTestCaseEnqueueServicePath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"TestCaseEnqueueService.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);
            string methodBody = ExtractCreateNewRunHistoryMethodBody(source);

            methodBody.Should().Contain("runHistoryEntity.RunGuid = Guid.NewGuid()",
                "Spec: single-owner-session-lifecycle/spec.md Change 5 — " +
                "CreateNewRunHistoryAsync MUST generate a new RunGuid for new " +
                "RunHistory records. 'Run From Start' is the only path that " +
                "generates a new RunGuid.");
        }

        /// <summary>
        /// UpdateExistingRunHistoryAsync MUST reset LastStepTime to null.
        /// LastStepTime is the per-step heartbeat field (Change 3); reusing a
        /// RunHistory record must clear stale heartbeat data from the prior run.
        /// </summary>
        [Test]
        public void UpdateExistingRunHistoryAsync_ResetsLastStepTime()
        {
            string sourcePath = ResolveTestCaseEnqueueServicePath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"TestCaseEnqueueService.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);
            string methodBody = ExtractUpdateExistingRunHistoryMethodBody(source);

            methodBody.Should().Contain("item.LastStepTime = null",
                "Spec: single-owner-session-lifecycle/spec.md Change 3/5 — " +
                "UpdateExistingRunHistoryAsync must reset LastStepTime=null to " +
                "clear stale heartbeat data from the prior run, alongside " +
                "StartRunTime=null and EndRunTime=null.");
        }

        #region ── Helpers: resolve source file paths ──

        private static string ResolveTestCaseEnqueueServicePath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseEnqueueService.cs");
        }

        private static string ExtractUpdateExistingRunHistoryMethodBody(string source)
        {
            int methodIdx = source.IndexOf(
                "private async Task<EnqueueTestCaseResult> UpdateExistingRunHistoryAsync(",
                StringComparison.Ordinal);
            methodIdx.Should().BeGreaterThan(-1,
                "UpdateExistingRunHistoryAsync method must exist in TestCaseEnqueueService.cs");

            int braceStart = source.IndexOf('{', methodIdx);
            braceStart.Should().BeGreaterThan(-1,
                "UpdateExistingRunHistoryAsync must have a body");

            int depth = 1;
            int i = braceStart + 1;
            while (i < source.Length && depth > 0)
            {
                if (source[i] == '{') depth++;
                else if (source[i] == '}') depth--;
                i++;
            }

            return source.Substring(methodIdx, i - methodIdx);
        }

        private static string ExtractCreateNewRunHistoryMethodBody(string source)
        {
            int methodIdx = source.IndexOf(
                "private async Task<EnqueueTestCaseResult> CreateNewRunHistoryAsync(",
                StringComparison.Ordinal);
            methodIdx.Should().BeGreaterThan(-1,
                "CreateNewRunHistoryAsync method must exist in TestCaseEnqueueService.cs");

            int braceStart = source.IndexOf('{', methodIdx);
            braceStart.Should().BeGreaterThan(-1,
                "CreateNewRunHistoryAsync must have a body");

            int depth = 1;
            int i = braceStart + 1;
            while (i < source.Length && depth > 0)
            {
                if (source[i] == '{') depth++;
                else if (source[i] == '}') depth--;
                i++;
            }

            return source.Substring(methodIdx, i - methodIdx);
        }

        #endregion
    }
}
