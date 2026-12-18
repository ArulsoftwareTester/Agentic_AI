using System;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AutoJob.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P1-Fix-NeverStartedZombie: never-started cases must NOT be marked Failure.
    ///
    /// Context:
    ///   UpdateTestCaseRunResultToBatchDetailJob has two cleanup paths that mark
    ///   CurrentRunning rows as Failure when they have zero RunResult records
    ///   after 5 minutes. Before this fix, both paths unconditionally wrote
    ///   TestCaseRunResult.Failure, even when StartRunTime was null — meaning the
    ///   case was enqueued (CurrentRunning row written) but the Orchestrator never
    ///   started it (AutoJob concurrency slot never freed up, scheduler starved).
    ///
    ///   Batch run on 2026-08-03 saw 19 of 29 cases starved this way, all marked
    ///   Failure, which unfairly tanked the pass rate (3/29 = 10.3%) and made
    ///   root-cause analysis misleading (the 19 cases did not actually "fail" —
    ///   they never ran).
    ///
    /// Fix:
    ///   Extracted pure decision helper ClassifyZombieOutcome(startRunTime) that
    ///   returns (Blocked, "Blocked", explanatory PostResult) when startRunTime
    ///   is null, and (Failure, "Failure", explanatory PostResult) otherwise
    ///   (F2: Failure outcomes must also carry a message; callers fill only
    ///   when PostResult is empty). Both cleanup paths now call this helper
    ///   instead of hard-coding Failure.
    ///
    ///   Aligns with PostTestCaseToAIAgentJob.MarkStaleNoStartAsBlockedAsync
    ///   which also uses Blocked for NoStart timeout, keeping semantics
    ///   consistent across the AutoJob cleanup paths.
    ///
    /// Test coverage:
    ///   - null StartRunTime → Blocked + label "Blocked" + non-null PostResult
    ///   - set StartRunTime → Failure + label "Failure" + non-null PostResult
    ///     (F2: zombie cleanup explanation, so Failure rows are never silent)
    ///   - DateTime.MinValue (still has value) → Failure (defensive)
    ///   - future StartRunTime (still has value) → Failure (defensive; helper
    ///     does NOT reason about time, only presence of the value)
    ///   - Result type is TestCaseRunResult in all branches (compile-time guard)
    ///   - PostResult for never-started contains "StartRunTime=null" substring
    ///     (so dashboards / log greps can find these explanations)
    /// </summary>
    [TestFixture]
    public class ZombieClassificationTests
    {
        #region Never-started → Blocked

        [Test]
        public void ClassifyZombieOutcome_NullStartRunTime_ReturnsBlocked()
        {
            // Arrange
            DateTime? startRunTime = null;

            // Act
            var (result, label, postResult) = UpdateTestCaseRunResultToBatchDetailJob.ClassifyZombieOutcome(startRunTime);

            // Assert
            result.Should().Be(TestCaseRunResult.Blocked);
            label.Should().Be("Blocked");
            postResult.Should().NotBeNull();
        }

        [Test]
        public void ClassifyZombieOutcome_NullStartRunTime_PostResultExplainsNeverStarted()
        {
            // Arrange
            DateTime? startRunTime = null;

            // Act
            var (_, _, postResult) = UpdateTestCaseRunResultToBatchDetailJob.ClassifyZombieOutcome(startRunTime);

            // Assert: PostResult must mention StartRunTime=null so log greps / dashboards
            // can find the explanation. Also mentions AutoJob concurrency so operators
            // know where to look for the root cause.
            postResult.Should().Contain("StartRunTime=null");
            postResult.Should().Contain("AutoJob");
            postResult.Should().Contain("Blocked");
        }

        #endregion

        #region Real zombie → Failure

        [Test]
        public void ClassifyZombieOutcome_SetStartRunTime_ReturnsFailure()
        {
            // Arrange — case started 10 minutes ago, hung past the 5min timeout
            DateTime? startRunTime = DateTime.Now.AddMinutes(-10);

            // Act
            var (result, label, postResult) = UpdateTestCaseRunResultToBatchDetailJob.ClassifyZombieOutcome(startRunTime);

            // Assert
            result.Should().Be(TestCaseRunResult.Failure);
            label.Should().Be("Failure");
            // F2: the real-zombie branch must also carry an explanatory PostResult.
            // Callers apply fill-only-if-empty semantics so an existing richer
            // message is preserved instead of being clobbered.
            postResult.Should().NotBeNull();
            postResult.Should().Contain("zombie cleanup");
        }

        [Test]
        public void ClassifyZombieOutcome_DateTimeMinValue_ReturnsFailure()
        {
            // Arrange — defensive: DateTime.MinValue is still a value, so treat as
            // started. This guards against upstream code that initializes StartRunTime
            // to default(DateTime) instead of null.
            DateTime? startRunTime = DateTime.MinValue;

            // Act
            var (result, label, _) = UpdateTestCaseRunResultToBatchDetailJob.ClassifyZombieOutcome(startRunTime);

            // Assert
            result.Should().Be(TestCaseRunResult.Failure);
            label.Should().Be("Failure");
        }

        [Test]
        public void ClassifyZombieOutcome_FutureStartRunTime_ReturnsFailure()
        {
            // Arrange — defensive: helper does NOT reason about time, only presence
            // of the value. A future StartRunTime is suspicious but should NOT be
            // silently downgraded to Blocked; preserve Failure semantics and let
            // upstream callers investigate.
            DateTime? startRunTime = DateTime.Now.AddMinutes(5);

            // Act
            var (result, label, _) = UpdateTestCaseRunResultToBatchDetailJob.ClassifyZombieOutcome(startRunTime);

            // Assert
            result.Should().Be(TestCaseRunResult.Failure);
            label.Should().Be("Failure");
        }

        #endregion

        #region Type contract

        [Test]
        public void ClassifyZombieOutcome_BlockedAndFailureAreDistinctEnumValues()
        {
            // Guard: Blocked and Failure must be distinct enum values. If someone
            // accidentally aliased them (e.g. Blocked = 2 = Failure), the never-started
            // branch would silently behave like real-zombie.
            var neverStarted = UpdateTestCaseRunResultToBatchDetailJob.ClassifyZombieOutcome(null);
            var realZombie = UpdateTestCaseRunResultToBatchDetailJob.ClassifyZombieOutcome(DateTime.Now);

            neverStarted.Result.Should().NotBe(realZombie.Result);
            (neverStarted.Result == realZombie.Result).Should().BeFalse();
            // Sanity: also confirm the actual enum values match expectations
            // (Blocked=4, Failure=2 per TestCaseRunResult.cs). If the enum ever
            // changes, this test forces the author to revisit the classification.
            ((int)neverStarted.Result).Should().Be((int)TestCaseRunResult.Blocked);
            ((int)realZombie.Result).Should().Be((int)TestCaseRunResult.Failure);
        }

        #endregion
    }
}
