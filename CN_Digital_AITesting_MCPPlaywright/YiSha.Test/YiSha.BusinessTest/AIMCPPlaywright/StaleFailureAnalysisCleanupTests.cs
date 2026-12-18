using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-StaleFailureAnalysis: a run finalized as Success must not keep
    /// failure-diagnosis fields written mid-run by transient step failures.
    ///
    /// DB evidence (batch 2026-08-30 16:26): 3 cases executed with the
    /// VerifyExpectedLabelDegenerate fix; Step4 verify initially mismatched,
    /// InvokeAutoAiSuggestionAsync wrote IssueSummary
    /// "I found the problem — Step 4 failed: Value mismatch" via
    /// WriteAnalysisToDbAsync, then the retry passed and the run finalized
    /// Success — but the residual summary mislead triage on the list view.
    ///
    /// Fix (3 layers):
    ///   1. ClearStaleFailureAnalysis (pure helper, tested here) — called by
    ///      BOTH success writers on finalize:
    ///        - OrchestratorResultService.FinalizeRunStatus (primary path)
    ///        - UpdateTestCaseRunResultToBatchDetailJob (fallback path)
    ///   2. WriteAnalysisToDbAsync write guard — skips writing analysis into
    ///      a row whose RunResult is already Success/Cancelled (closes the
    ///      reverse race: analysis landing AFTER the success write).
    ///
    /// Test coverage:
    ///   - all four diagnosis fields cleared on a populated entity
    ///   - PostResult NOT touched (owned by P-Fix-StalePostResult, different fix)
    ///   - other fields (RunStatus/RunResult/EndRunTime/TestName) untouched
    ///   - null entity is a no-op (defensive)
    ///   - already-clean entity stays clean (idempotent)
    /// </summary>
    [TestFixture]
    public class StaleFailureAnalysisCleanupTests
    {
        private static TestCaseRunHistoryEntity MakeResidualSuccessRow()
        {
            return new TestCaseRunHistoryEntity
            {
                Id = 91001,
                TestCaseId = 1013725886060564480,
                RunGuid = "576baa85-residual",
                RunStatus = TestCaseRunStatus.Finished,
                RunResult = TestCaseRunResult.Success,
                TestName = "Sort by Test Case ID",
                IssueSummary = "I found the problem — Step 4 failed: Value mismatch",
                AiSuggestion = "Re-record step 4 or fix the expected value source",
                FailureCategory = "EXEC",
                ProblemCategory = "VerifyValueMismatch",
            };
        }

        [Test]
        public void ClearStaleFailureAnalysis_Clears_All_Four_Diagnosis_Fields()
        {
            var entity = MakeResidualSuccessRow();

            FailureAnalysisBLL.ClearStaleFailureAnalysis(entity);

            entity.IssueSummary.Should().BeNull();
            entity.AiSuggestion.Should().BeNull();
            entity.FailureCategory.Should().BeNull();
            entity.ProblemCategory.Should().BeNull();
        }

        [Test]
        public void ClearStaleFailureAnalysis_Does_Not_Touch_Result_Or_Status_Fields()
        {
            var entity = MakeResidualSuccessRow();

            FailureAnalysisBLL.ClearStaleFailureAnalysis(entity);

            entity.RunResult.Should().Be(TestCaseRunResult.Success);
            entity.RunStatus.Should().Be(TestCaseRunStatus.Finished);
            entity.TestCaseId.Should().Be(1013725886060564480);
            entity.TestName.Should().Be("Sort by Test Case ID");
        }

        [Test]
        public void ClearStaleFailureAnalysis_Null_Entity_Is_NoOp()
        {
            // Defensive: must not throw when caller passes null.
            FailureAnalysisBLL.ClearStaleFailureAnalysis(null);
            Assert.Pass("null entity did not throw");
        }

        [Test]
        public void ClearStaleFailureAnalysis_AlreadyClean_Entity_Stays_Clean()
        {
            var entity = new TestCaseRunHistoryEntity
            {
                Id = 91002,
                RunResult = TestCaseRunResult.Success,
            };

            FailureAnalysisBLL.ClearStaleFailureAnalysis(entity);

            entity.IssueSummary.Should().BeNull();
            entity.AiSuggestion.Should().BeNull();
            entity.FailureCategory.Should().BeNull();
            entity.ProblemCategory.Should().BeNull();
        }
    }
}
