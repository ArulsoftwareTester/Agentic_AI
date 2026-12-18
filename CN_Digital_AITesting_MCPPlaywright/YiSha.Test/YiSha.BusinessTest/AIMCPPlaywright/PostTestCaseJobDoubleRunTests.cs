using System.Collections.Generic;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AutoJob.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P8-Fix-DoubleRun: AutoJob second alreadyRunning check unit tests.
    ///
    /// Context:
    ///   PostTestCaseToAIAgentJob.ExecuteAsync has a ~5s gap between the first
    ///   alreadyRunning check (L262) and ExecuteViaOrchestrator (L439). During
    ///   this gap, DirectRun (TestCaseController.TryDirectRunOrchestratorAsync)
    ///   may write a CurrentRunning record for the same TestCaseId. Without a
    ///   second check, AutoJob would start a second Orchestrator → MCP session
    ///   collision → Step 1 fails with "Session does not exist".
    ///
    /// Fix:
    ///   Extracted pure decision helper ShouldSkipExecuteViaOrchestrator(data)
    ///   that returns (true, runGuid) when DirectRun has already started, or
    ///   (false, null) when AutoJob should proceed. Called right before L439.
    ///
    /// Test coverage:
    ///   - null data → should NOT skip (no CurrentRunning record)
    ///   - empty list → should NOT skip
    ///   - single record → should skip, return its RunGuid
    ///   - multiple records → should skip, return first RunGuid (defensive)
    ///   - record with null RunGuid → should skip, return null RunGuid
    ///   - record with empty RunGuid → should skip, return empty string
    ///
    /// Race window contract:
    ///   The helper makes a binary decision based on DB state at call time.
    ///   A ~10ms residual race exists between this check and ExecuteViaOrchestrator
    ///   entry. This is acceptable because both sides write CurrentRunning
    ///   synchronously before launching Orchestrator (Task.Run), so the loser
    ///   of a true race will see the winner's record on next AutoJob poll.
    /// </summary>
    [TestFixture]
    public class PostTestCaseJobDoubleRunTests
    {
        #region Should NOT skip — no existing CurrentRunning record

        [Test]
        public void ShouldSkipExecuteViaOrchestrator_NullData_ReturnsFalse()
        {
            // Arrange
            IReadOnlyList<TestCaseCurrentRunningEntity> data = null;

            // Act
            var (shouldSkip, runGuid) = PostTestCaseToAIAgentJob.ShouldSkipExecuteViaOrchestrator(data);

            // Assert
            shouldSkip.Should().BeFalse("null data means no DirectRun has written CurrentRunning yet");
            runGuid.Should().BeNull();
        }

        [Test]
        public void ShouldSkipExecuteViaOrchestrator_EmptyList_ReturnsFalse()
        {
            // Arrange
            IReadOnlyList<TestCaseCurrentRunningEntity> data = new List<TestCaseCurrentRunningEntity>();

            // Act
            var (shouldSkip, runGuid) = PostTestCaseToAIAgentJob.ShouldSkipExecuteViaOrchestrator(data);

            // Assert
            shouldSkip.Should().BeFalse("empty list means no CurrentRunning record for this TestCaseId");
            runGuid.Should().BeNull();
        }

        #endregion

        #region Should skip — DirectRun has written CurrentRunning

        [Test]
        public void ShouldSkipExecuteViaOrchestrator_SingleRecord_ReturnsTrueWithRunGuid()
        {
            // Arrange — simulate DirectRun wrote CurrentRunning with this RunGuid
            const string directRunRunGuid = "b468f43f-2e1d-4075-85d0-63167a9ccaf3";
            IReadOnlyList<TestCaseCurrentRunningEntity> data = new List<TestCaseCurrentRunningEntity>
            {
                new TestCaseCurrentRunningEntity { RunGuid = directRunRunGuid, TestCaseId = 995011819024162816 }
            };

            // Act
            var (shouldSkip, runGuid) = PostTestCaseToAIAgentJob.ShouldSkipExecuteViaOrchestrator(data);

            // Assert
            shouldSkip.Should().BeTrue("DirectRun has already started — must skip to prevent duplicate McpLogin");
            runGuid.Should().Be(directRunRunGuid, "RunGuid is used for diagnostic logging");
        }

        [Test]
        public void ShouldSkipExecuteViaOrchestrator_MultipleRecords_ReturnsTrueWithFirstRunGuid()
        {
            // Arrange — defensive: should never happen in practice (uniqueness constraint),
            // but if it does, we still skip and use the first record's RunGuid for logging.
            const string firstRunGuid = "first-run-guid";
            const string secondRunGuid = "second-run-guid";
            IReadOnlyList<TestCaseCurrentRunningEntity> data = new List<TestCaseCurrentRunningEntity>
            {
                new TestCaseCurrentRunningEntity { RunGuid = firstRunGuid, TestCaseId = 1 },
                new TestCaseCurrentRunningEntity { RunGuid = secondRunGuid, TestCaseId = 1 }
            };

            // Act
            var (shouldSkip, runGuid) = PostTestCaseToAIAgentJob.ShouldSkipExecuteViaOrchestrator(data);

            // Assert
            shouldSkip.Should().BeTrue("any CurrentRunning record means DirectRun started");
            runGuid.Should().Be(firstRunGuid, "first record's RunGuid is used for logging (defensive)");
        }

        #endregion

        #region Edge cases — null/empty RunGuid in record

        [Test]
        public void ShouldSkipExecuteViaOrchestrator_RecordWithNullRunGuid_ReturnsTrueWithNull()
        {
            // Arrange — defensive: RunGuid should never be null in practice, but
            // the helper should not throw if it is.
            IReadOnlyList<TestCaseCurrentRunningEntity> data = new List<TestCaseCurrentRunningEntity>
            {
                new TestCaseCurrentRunningEntity { RunGuid = null, TestCaseId = 1 }
            };

            // Act
            var (shouldSkip, runGuid) = PostTestCaseToAIAgentJob.ShouldSkipExecuteViaOrchestrator(data);

            // Assert
            shouldSkip.Should().BeTrue("record exists even if RunGuid is null — skip to be safe");
            runGuid.Should().BeNull("RunGuid is null in the record");
        }

        [Test]
        public void ShouldSkipExecuteViaOrchestrator_RecordWithEmptyRunGuid_ReturnsTrueWithEmpty()
        {
            // Arrange
            IReadOnlyList<TestCaseCurrentRunningEntity> data = new List<TestCaseCurrentRunningEntity>
            {
                new TestCaseCurrentRunningEntity { RunGuid = "", TestCaseId = 1 }
            };

            // Act
            var (shouldSkip, runGuid) = PostTestCaseToAIAgentJob.ShouldSkipExecuteViaOrchestrator(data);

            // Assert
            shouldSkip.Should().BeTrue("record exists — skip regardless of RunGuid value");
            runGuid.Should().Be("", "RunGuid is empty string in the record (pass-through)");
        }

        #endregion

        #region Race window contract — behavior is based on DB state at call time

        [Test]
        public void ShouldSkipExecuteViaOrchestrator_AtomicDecision_ReturnsConsistentResultForSameInput()
        {
            // Arrange — same input must produce same output (pure function contract)
            IReadOnlyList<TestCaseCurrentRunningEntity> data = new List<TestCaseCurrentRunningEntity>
            {
                new TestCaseCurrentRunningEntity { RunGuid = "stable-guid", TestCaseId = 42 }
            };

            // Act — call twice
            var result1 = PostTestCaseToAIAgentJob.ShouldSkipExecuteViaOrchestrator(data);
            var result2 = PostTestCaseToAIAgentJob.ShouldSkipExecuteViaOrchestrator(data);

            // Assert — pure function: same input → same output
            result1.Should().Be(result2, "helper is a pure function — same input must yield same output");
            result1.shouldSkip.Should().BeTrue();
            result1.runGuid.Should().Be("stable-guid");
        }

        #endregion

        #region Regression — the bug we are fixing

        [Test]
        public void Regression_DoubleRunRace_B468F43F_WithoutSecondCheck_AutoJobWouldStartSecondOrchestrator()
        {
            /* Regression test for the specific bug:
             *   runGuid=b468f43f-2e1d-4075-85d0-63167a9ccaf3 (2026-07-21)
             *
             * Timeline:
             *   20:32:01.545 — AutoJob L262 first check: no CurrentRunning found
             *   20:32:02.358 — DirectRun writes CurrentRunning
             *   20:32:07.228 — AutoJob calls ExecuteViaOrchestrator without rechecking
             *   20:32:14.993 — Second McpLogin fails: "Target page has been closed"
             *
             * Fix: second check at L443 queries CurrentRunning again.
             * This test simulates the state at L443 — DirectRun's record exists.
             *
             * If the helper returns false (don't skip), the bug would reproduce:
             * AutoJob would call ExecuteViaOrchestrator, start a second Orchestrator,
             * and both would call McpLogin → session collision → Step 1 fails. */

            // Arrange — state at the moment of second check: DirectRun already wrote
            IReadOnlyList<TestCaseCurrentRunningEntity> secondCheckData = new List<TestCaseCurrentRunningEntity>
            {
                new TestCaseCurrentRunningEntity
                {
                    RunGuid = "b468f43f-2e1d-4075-85d0-63167a9ccaf3",
                    TestCaseId = 995011819024162816
                }
            };

            // Act
            var (shouldSkip, _) = PostTestCaseToAIAgentJob.ShouldSkipExecuteViaOrchestrator(secondCheckData);

            // Assert — must skip, otherwise the bug reproduces
            shouldSkip.Should().BeTrue(
                "because DirectRun already started; without this skip, AutoJob would launch a second " +
                "Orchestrator causing MCP session collision and Step 1 failure");
        }

        #endregion
    }
}
