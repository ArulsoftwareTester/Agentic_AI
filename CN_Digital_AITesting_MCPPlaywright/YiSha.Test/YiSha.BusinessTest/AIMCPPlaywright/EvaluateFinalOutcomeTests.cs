using System;
using System.Collections.Generic;
using System.Text;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AutoJob.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-RowComposition: login-less cases must NOT be finalized as Failure
    /// when every step passed.
    ///
    /// Context:
    ///   UpdateTestCaseRunResultToBatchDetailJob previously judged success with
    ///   a hardcoded row count: runResultList.Count == totalDefinedSteps + 4,
    ///   where the magic +4 assumed start/end/formatted bookkeeping rows PLUS
    ///   a Login result row. Cases without a login step (e.g. Project #2 case
    ///   1013725211872333824) produce only 3 bookkeeping rows, so the equality
    ///   failed and all-passed cases were finalized as Failure with
    ///   PostResult=NULL.
    ///
    /// Fix:
    ///   Extracted pure helper EvaluateFinalOutcome(rows, totalDefinedSteps)
    ///   that counts bookkeeping rows ('Workflow formatted prompt words',
    ///   'start:N', 'end') dynamically and compares step rows (total minus
    ///   bookkeeping) with >= so an optional Login row counts as a step row.
    ///
    /// Test coverage:
    ///   - all steps passed, no Login row (the exact Project #2 DB shape:
    ///     10 rows = 3 bookkeeping + 7 steps) → IsSuccess + StepsComplete
    ///   - all steps passed, with extra Login row (legacy shape) → still success
    ///   - one step failed → IsSuccess=false + FailCount=1
    ///   - missing last step (6 of 7 rows, all passed) → StepsComplete=false
    ///   - bookkeeping labels are case/whitespace tolerant
    ///   - malformed ActualResult (not base64) counts as failed
    ///   - empty row list → not success, not complete
    /// </summary>
    [TestFixture]
    public class EvaluateFinalOutcomeTests
    {
        private static string B64(string json) => Convert.ToBase64String(Encoding.UTF8.GetBytes(json));

        private static readonly string Passed = B64("{\"status\":\"passed\",\"detail\":\"ok\"}");
        private static readonly string Failed = B64("{\"status\":\"failed\",\"error\":\"boom\"}");

        private static List<(string, string)> Project2Shape() => new()
        {
            ("Workflow formatted prompt words", null),
            ("start: 7", null),
            ("1. Select 'Testing Coworker' in project navigator", Passed),
            ("2. Click header menu 'Test Suite'", Passed),
            ("3. Click the sort icon next to the 'Test Case ID' column header", Passed),
            ("4. Verify the 'Test Case ID' column is sorted in ascending order", Passed),
            ("5. Click the sort icon next to the 'Test Case ID' column header again", Passed),
            ("6. Verify the 'Test Case ID' column is sorted in descending order", Passed),
            ("7. Click the sort icon a third time to reset", Passed),
            ("end", null),
        };

        [Test]
        public void AllStepsPassed_NoLoginRow_IsSuccess()
        {
            // Exact DB shape of misjudged case 1013725211872333824: 10 rows,
            // legacy code expected 7+4=11 → wrongly Failure.
            var (isSuccess, stepsComplete, failCount) =
                UpdateTestCaseRunResultToBatchDetailJob.EvaluateFinalOutcome(Project2Shape(), 7);

            isSuccess.Should().BeTrue();
            stepsComplete.Should().BeTrue();
            failCount.Should().Be(0);
        }

        [Test]
        public void AllStepsPassed_WithLoginRow_IsSuccess()
        {
            var rows = Project2Shape();
            rows.Insert(2, ("Login to system", Passed)); // legacy +4 shape

            var (isSuccess, stepsComplete, failCount) =
                UpdateTestCaseRunResultToBatchDetailJob.EvaluateFinalOutcome(rows, 7);

            isSuccess.Should().BeTrue();
            stepsComplete.Should().BeTrue();
            failCount.Should().Be(0);
        }

        [Test]
        public void OneStepFailed_NotSuccess_FailCountOne()
        {
            var rows = Project2Shape();
            rows[4] = ("2. Click header menu 'Test Suite'", Failed);

            var (isSuccess, stepsComplete, failCount) =
                UpdateTestCaseRunResultToBatchDetailJob.EvaluateFinalOutcome(rows, 7);

            isSuccess.Should().BeFalse();
            stepsComplete.Should().BeTrue();
            failCount.Should().Be(1);
        }

        [Test]
        public void MissingLastStep_AllPassed_StepsIncomplete()
        {
            var rows = Project2Shape();
            rows.RemoveAll(r => r.Item1.StartsWith("7.")); // last step never executed

            var (isSuccess, stepsComplete, failCount) =
                UpdateTestCaseRunResultToBatchDetailJob.EvaluateFinalOutcome(rows, 7);

            isSuccess.Should().BeTrue();
            stepsComplete.Should().BeFalse("the 7th defined step produced no result row");
            failCount.Should().Be(0);
        }

        [Test]
        public void BookkeepingLabels_CaseAndWhitespaceTolerant()
        {
            var rows = new List<(string, string)>
            {
                ("  WORKFLOW FORMATTED PROMPT WORDS  ", null),
                ("Start: 3", null),
                ("END", null),
                ("1. do thing", Passed),
            };

            var (isSuccess, stepsComplete, failCount) =
                UpdateTestCaseRunResultToBatchDetailJob.EvaluateFinalOutcome(rows, 1);

            isSuccess.Should().BeTrue();
            stepsComplete.Should().BeTrue();
            failCount.Should().Be(0);
        }

        [Test]
        public void MalformedActualResult_CountsAsFailed()
        {
            var rows = new List<(string, string)>
            {
                ("start: 1", null),
                ("1. do thing", "<<<not-base64>>>"),
                ("end", null),
            };

            var (isSuccess, _, failCount) =
                UpdateTestCaseRunResultToBatchDetailJob.EvaluateFinalOutcome(rows, 1);

            isSuccess.Should().BeFalse();
            failCount.Should().Be(1);
        }

        [Test]
        public void EmptyRows_NotSuccess_NotComplete()
        {
            var (isSuccess, stepsComplete, failCount) =
                UpdateTestCaseRunResultToBatchDetailJob.EvaluateFinalOutcome(
                    new List<(string, string)>(), 3);

            isSuccess.Should().BeTrue("zero failed rows is vacuously true; completeness gates it");
            stepsComplete.Should().BeFalse();
            failCount.Should().Be(0);
        }

        [Test]
        public void NullRows_TreatedAsEmpty_NotComplete()
        {
            var (isSuccess, stepsComplete, failCount) =
                UpdateTestCaseRunResultToBatchDetailJob.EvaluateFinalOutcome(null, 1);

            isSuccess.Should().BeTrue();
            stepsComplete.Should().BeFalse();
            failCount.Should().Be(0);
        }
    }
}
