using System;
using System.Collections.Generic;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AutoJob.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P1-PrecheckAudit (2026-09-03): batch completion must auto-compute the
    /// precheck false-positive (FP) rate — cases whose TestCaseEntity.PrecheckResult
    /// is "passed" but whose run history verdict is Failure — and alert when the
    /// rate crosses the threshold.
    ///
    /// Context:
    ///   The dealforce batch run on 2026-09-03 prechecked 218 cases: 208 passed
    ///   precheck, but 5 of those failed at runtime with page.goto timeouts to
    ///   removed views (dashboard/summary). The FP signal was only discovered by
    ///   manual triage — the platform had no automated precheck-vs-runtime
    ///   disagreement check.
    ///
    /// Fix:
    ///   UpdateBatchRunStatusToBatchDetailJob now computes
    ///   ComputePrecheckAudit(runRows, precheckByTestCaseId) when a batch
    ///   finishes, logs an alert (LogHelper.Warn + DebugInfo) when
    ///   ShouldAlert=true, and extends the batch-completion webhook payload
    ///   with precheckPassed / precheckFalsePositives / precheckFpRate.
    ///
    /// Test coverage:
    ///   - exact dealforce shape: 208 passed precheck, 5 FP → ~2.4% → no alert
    ///     (under the 10% threshold)
    ///   - 20% FP rate with >= 5 precheck-passed cases → alert fires
    ///   - high FP rate but only 4 precheck-passed cases (below min sample) →
    ///     no alert (small-batch noise guard)
    ///   - precheck failed / skipped / not_run cases are excluded from the FP
    ///     denominator (cannot be false positives)
    ///   - runtime Blocked is NOT an FP (scheduler skip ≠ precheck contradiction)
    ///   - missing TestCaseEntity (deleted case) → treated as not_run, excluded
    ///   - null / empty precheck string → treated as not_run
    ///   - empty run rows → zero rate, no alert, no division by zero
    ///   - all precheck-passed and all succeeded → 0% FP, no alert
    /// </summary>
    [TestFixture]
    public class PrecheckAuditTests
    {
        private static Dictionary<long, string> Precheck(params (long id, string result)[] entries)
        {
            var dict = new Dictionary<long, string>();
            foreach (var (id, result) in entries)
            {
                dict[id] = result;
            }
            return dict;
        }

        [Test]
        public void DealforceShape_5FpOf208Passed_IsUnderThreshold_NoAlert()
        {
            var rows = new List<(long, int)>();
            var precheck = new Dictionary<long, string>();
            for (long i = 1; i <= 208; i++)
            {
                var runResult = i <= 5
                    ? (int)TestCaseRunResult.Failure   // the 5 goto-timeout FPs
                    : (int)TestCaseRunResult.Success;
                rows.Add((i, runResult));
                precheck[i] = "passed";
            }

            var audit = UpdateBatchRunStatusToBatchDetailJob.ComputePrecheckAudit(rows, precheck);

            audit.TotalCases.Should().Be(208);
            audit.PrecheckPassed.Should().Be(208);
            audit.FalsePositives.Should().Be(5);
            audit.FpRate.Should().BeApproximately(5.0 / 208.0, 0.0001);
            audit.ShouldAlert.Should().BeFalse("2.4% FP rate is under the 10% threshold");
        }

        [Test]
        public void TwentyPercentFpRateWithSufficientSample_Alerts()
        {
            var rows = new List<(long, int)>
            {
                (1, (int)TestCaseRunResult.Failure),
                (2, (int)TestCaseRunResult.Failure),
                (3, (int)TestCaseRunResult.Success),
                (4, (int)TestCaseRunResult.Success),
                (5, (int)TestCaseRunResult.Success),
                (6, (int)TestCaseRunResult.Success),
                (7, (int)TestCaseRunResult.Success),
                (8, (int)TestCaseRunResult.Success),
                (9, (int)TestCaseRunResult.Success),
                (10, (int)TestCaseRunResult.Success),
            };
            var precheck = Precheck(
                (1, "passed"), (2, "passed"), (3, "passed"), (4, "passed"), (5, "passed"),
                (6, "passed"), (7, "passed"), (8, "passed"), (9, "passed"), (10, "passed"));

            var audit = UpdateBatchRunStatusToBatchDetailJob.ComputePrecheckAudit(rows, precheck);

            audit.FalsePositives.Should().Be(2);
            audit.FpRate.Should().BeApproximately(0.2, 0.0001);
            audit.ShouldAlert.Should().BeTrue("20% FP over 10 precheck-passed cases crosses the threshold");
            audit.FpTestCaseIds.Should().BeEquivalentTo(new long[] { 1, 2 });
        }

        [Test]
        public void HighFpRateBelowMinSample_NoAlert()
        {
            // 1/4 = 25% — above threshold, but sample (4) < min sample (5).
            var rows = new List<(long, int)>
            {
                (1, (int)TestCaseRunResult.Failure),
                (2, (int)TestCaseRunResult.Success),
                (3, (int)TestCaseRunResult.Success),
                (4, (int)TestCaseRunResult.Success),
            };
            var precheck = Precheck((1, "passed"), (2, "passed"), (3, "passed"), (4, "passed"));

            var audit = UpdateBatchRunStatusToBatchDetailJob.ComputePrecheckAudit(rows, precheck);

            audit.FpRate.Should().BeApproximately(0.25, 0.0001);
            audit.ShouldAlert.Should().BeFalse("4 precheck-passed cases is below the min sample of 5");
        }

        [Test]
        public void NonPassedPrecheckResults_ExcludedFromDenominator()
        {
            var rows = new List<(long, int)>
            {
                (1, (int)TestCaseRunResult.Failure), // precheck failed → not an FP
                (2, (int)TestCaseRunResult.Failure), // precheck skipped → not an FP
                (3, (int)TestCaseRunResult.Failure), // precheck not_run → not an FP
                (4, (int)TestCaseRunResult.Failure), // precheck passed → FP
                (5, (int)TestCaseRunResult.Success),
            };
            var precheck = Precheck((1, "failed"), (2, "skipped"), (3, "not_run"), (4, "passed"), (5, "passed"));

            var audit = UpdateBatchRunStatusToBatchDetailJob.ComputePrecheckAudit(rows, precheck);

            audit.PrecheckPassed.Should().Be(2);
            audit.PrecheckNotPassed.Should().Be(3);
            audit.FalsePositives.Should().Be(1);
            audit.FpRate.Should().BeApproximately(0.5, 0.0001);
            audit.ShouldAlert.Should().BeFalse("2 precheck-passed cases is below the min sample of 5");
        }

        [Test]
        public void RuntimeBlocked_IsNotAFp()
        {
            // Scheduler-starved Blocked cases never contradicted the precheck.
            var rows = new List<(long, int)>
            {
                (1, (int)TestCaseRunResult.Blocked),
                (2, (int)TestCaseRunResult.Blocked),
                (3, (int)TestCaseRunResult.Blocked),
                (4, (int)TestCaseRunResult.Blocked),
                (5, (int)TestCaseRunResult.Blocked),
                (6, (int)TestCaseRunResult.Failure), // the only real FP
            };
            var precheck = Precheck(
                (1, "passed"), (2, "passed"), (3, "passed"),
                (4, "passed"), (5, "passed"), (6, "passed"));

            var audit = UpdateBatchRunStatusToBatchDetailJob.ComputePrecheckAudit(rows, precheck);

            audit.PrecheckPassed.Should().Be(6);
            audit.FalsePositives.Should().Be(1);
            audit.FpTestCaseIds.Should().BeEquivalentTo(new long[] { 6 });
        }

        [Test]
        public void MissingCaseEntity_TreatedAsNotRun()
        {
            var rows = new List<(long, int)>
            {
                (1, (int)TestCaseRunResult.Failure), // entity deleted → not_run → not an FP
                (2, (int)TestCaseRunResult.Failure),
            };
            var precheck = Precheck((2, "passed")); // id 1 missing entirely

            var audit = UpdateBatchRunStatusToBatchDetailJob.ComputePrecheckAudit(rows, precheck);

            audit.PrecheckPassed.Should().Be(1);
            audit.PrecheckNotPassed.Should().Be(1);
            audit.FalsePositives.Should().Be(1);
            audit.FpTestCaseIds.Should().BeEquivalentTo(new long[] { 2 });
        }

        [Test]
        public void EmptyPrecheckString_TreatedAsNotRun()
        {
            var rows = new List<(long, int)> { (1, (int)TestCaseRunResult.Failure) };
            var precheck = Precheck((1, ""), (2, null));

            var audit = UpdateBatchRunStatusToBatchDetailJob.ComputePrecheckAudit(rows, precheck);

            audit.PrecheckPassed.Should().Be(0);
            audit.PrecheckNotPassed.Should().Be(1);
            audit.FalsePositives.Should().Be(0);
            audit.FpRate.Should().Be(0.0);
        }

        [Test]
        public void EmptyRunRows_ZeroRate_NoAlert_NoDivisionByZero()
        {
            var audit = UpdateBatchRunStatusToBatchDetailJob.ComputePrecheckAudit(
                new List<(long, int)>(), new Dictionary<long, string>());

            audit.TotalCases.Should().Be(0);
            audit.FpRate.Should().Be(0.0);
            audit.ShouldAlert.Should().BeFalse();
        }

        [Test]
        public void NullRunRows_HandledGracefully()
        {
            var audit = UpdateBatchRunStatusToBatchDetailJob.ComputePrecheckAudit(
                null, new Dictionary<long, string>());

            audit.TotalCases.Should().Be(0);
            audit.FpRate.Should().Be(0.0);
        }

        [Test]
        public void AllPrecheckPassedAllSucceeded_ZeroFp()
        {
            var rows = new List<(long, int)>();
            var precheck = new Dictionary<long, string>();
            for (long i = 1; i <= 20; i++)
            {
                rows.Add((i, (int)TestCaseRunResult.Success));
                precheck[i] = "passed";
            }

            var audit = UpdateBatchRunStatusToBatchDetailJob.ComputePrecheckAudit(rows, precheck);

            audit.FalsePositives.Should().Be(0);
            audit.FpRate.Should().Be(0.0);
            audit.ShouldAlert.Should().BeFalse();
        }

        [Test]
        public void ThresholdConstants_MatchDocumentedValues()
        {
            UpdateBatchRunStatusToBatchDetailJob.PrecheckFpRateAlertThreshold.Should().Be(0.10);
            UpdateBatchRunStatusToBatchDetailJob.PrecheckFpMinSampleForAlert.Should().Be(5);
        }
    }
}
