using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util.Model;
using Xunit;

namespace YiSha.Business.Tests.AIMCPPlaywright
{
    /// <summary>
    /// Phase 3.3 — Unit tests for <see cref="CaseHealthTracker"/>.
    /// Uses a stub subclass of <see cref="TestCaseRunHistoryEntityBLL"/> (both
    /// GetList and SaveForm are virtual) to avoid DB access and the need for Moq.
    /// </summary>
    public class CaseHealthTrackerTests
    {
        private const long TestTestCaseId = 1;
        private static readonly DateTime BaseTime = new DateTime(2026, 1, 1, 12, 0, 0);

        #region GetHealthScore

        [Fact]
        public async Task GetHealthScore_5Successes_Returns1_0()
        {
            var data = Enumerable.Range(0, 5)
                .Select(i => MakeRun(i + 1, i, TestCaseRunResult.Success))
                .ToList();
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            double score = await tracker.GetHealthScore(TestTestCaseId);

            Assert.Equal(1.0, score);
        }

        [Fact]
        public async Task GetHealthScore_3Failures2Successes_Returns0_4()
        {
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Failure, "err"),
                MakeRun(2, 1, TestCaseRunResult.Failure, "err"),
                MakeRun(3, 2, TestCaseRunResult.Failure, "err"),
                MakeRun(4, 3, TestCaseRunResult.Success),
                MakeRun(5, 4, TestCaseRunResult.Success),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            double score = await tracker.GetHealthScore(TestTestCaseId);

            // 2 successes / 5 runs = 0.4
            Assert.Equal(0.4, score, precision: 5);
        }

        [Fact]
        public async Task GetHealthScore_5Failures_Returns0_0()
        {
            var data = Enumerable.Range(0, 5)
                .Select(i => MakeRun(i + 1, i, TestCaseRunResult.Failure, "err"))
                .ToList();
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            double score = await tracker.GetHealthScore(TestTestCaseId);

            Assert.Equal(0.0, score);
        }

        #endregion

        #region GetConsecutiveFailureCount

        [Fact]
        public async Task GetConsecutiveFailureCount_MostRecentSucceeded_Returns0()
        {
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Success), // most recent = success
                MakeRun(2, 1, TestCaseRunResult.Failure, "err"),
                MakeRun(3, 2, TestCaseRunResult.Failure, "err"),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            int count = await tracker.GetConsecutiveFailureCount(TestTestCaseId);

            Assert.Equal(0, count);
        }

        [Fact]
        public async Task GetConsecutiveFailureCount_3ConsecutiveFailures_Returns3()
        {
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Failure, "err"), // most recent
                MakeRun(2, 1, TestCaseRunResult.Failure, "err"),
                MakeRun(3, 2, TestCaseRunResult.Failure, "err"),
                MakeRun(4, 3, TestCaseRunResult.Success),        // breaks the chain
                MakeRun(5, 4, TestCaseRunResult.Failure, "err"),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            int count = await tracker.GetConsecutiveFailureCount(TestTestCaseId);

            Assert.Equal(3, count);
        }

        #endregion

        #region ShouldClassifyAsHarness

        [Fact]
        public async Task ShouldClassifyAsHarness_3FailuresWithButtonNotFound_ReturnsTrue()
        {
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Failure, "button not found: Submit"),
                MakeRun(2, 1, TestCaseRunResult.Failure, "button not found: Save"),
                MakeRun(3, 2, TestCaseRunResult.Failure, "button not found: Cancel"),
                MakeRun(4, 3, TestCaseRunResult.Success),
                MakeRun(5, 4, TestCaseRunResult.Success),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            bool result = await tracker.ShouldClassifyAsHarness(TestTestCaseId);

            Assert.True(result);
        }

        [Fact]
        public async Task ShouldClassifyAsHarness_3FailuresWithTimeout_ReturnsFalse()
        {
            // Timeout is an EXEC failure, not a HARNESS pattern.
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Failure, "timeout waiting for page load"),
                MakeRun(2, 1, TestCaseRunResult.Failure, "timeout: element click failed"),
                MakeRun(3, 2, TestCaseRunResult.Failure, "timeout: navigation took too long"),
                MakeRun(4, 3, TestCaseRunResult.Success),
                MakeRun(5, 4, TestCaseRunResult.Success),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            bool result = await tracker.ShouldClassifyAsHarness(TestTestCaseId);

            Assert.False(result);
        }

        [Fact]
        public async Task ShouldClassifyAsHarness_2Failures_ReturnsFalse()
        {
            // Below the 3-consecutive-failure threshold.
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Failure, "button not found: Submit"),
                MakeRun(2, 1, TestCaseRunResult.Failure, "button not found: Save"),
                MakeRun(3, 2, TestCaseRunResult.Success), // only 2 consecutive
                MakeRun(4, 3, TestCaseRunResult.Success),
                MakeRun(5, 4, TestCaseRunResult.Success),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            bool result = await tracker.ShouldClassifyAsHarness(TestTestCaseId);

            Assert.False(result);
        }

        #endregion

        #region GetSameCategoryFailureCount (Task 8.1)

        [Fact]
        public async Task GetSameCategoryFailureCount_3SameCategoryFailures_Returns3()
        {
            // 3 EXEC failures (not consecutive — success in the middle),
            // most recent failure is EXEC → should count all 3 EXEC failures.
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Failure, "err", "EXEC"),
                MakeRun(2, 1, TestCaseRunResult.Success),
                MakeRun(3, 2, TestCaseRunResult.Failure, "err", "EXEC"),
                MakeRun(4, 3, TestCaseRunResult.Failure, "err", "EXEC"),
                MakeRun(5, 4, TestCaseRunResult.Success),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            int count = await tracker.GetSameCategoryFailureCount(TestTestCaseId);

            Assert.Equal(3, count);
        }

        [Fact]
        public async Task GetSameCategoryFailureCount_2SameCategoryFailures_Returns2()
        {
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Failure, "err", "EXEC"),
                MakeRun(2, 1, TestCaseRunResult.Failure, "err", "EXEC"),
                MakeRun(3, 2, TestCaseRunResult.Success),
                MakeRun(4, 3, TestCaseRunResult.Success),
                MakeRun(5, 4, TestCaseRunResult.Success),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            int count = await tracker.GetSameCategoryFailureCount(TestTestCaseId);

            Assert.Equal(2, count);
        }

        [Fact]
        public async Task GetSameCategoryFailureCount_MixedCategories_CountsOnlyMostRecentCategory()
        {
            // Most recent failure is HARNESS, but 3 EXEC failures also exist.
            // Should only count HARNESS failures (1), not EXEC (3).
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Failure, "element not found", "HARNESS"),
                MakeRun(2, 1, TestCaseRunResult.Failure, "err", "EXEC"),
                MakeRun(3, 2, TestCaseRunResult.Failure, "err", "EXEC"),
                MakeRun(4, 3, TestCaseRunResult.Failure, "err", "EXEC"),
                MakeRun(5, 4, TestCaseRunResult.Success),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            int count = await tracker.GetSameCategoryFailureCount(TestTestCaseId);

            Assert.Equal(1, count);
        }

        [Fact]
        public async Task GetSameCategoryFailureCount_MostRecentIsSuccess_Returns0()
        {
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Success),
                MakeRun(2, 1, TestCaseRunResult.Failure, "err", "EXEC"),
                MakeRun(3, 2, TestCaseRunResult.Failure, "err", "EXEC"),
                MakeRun(4, 3, TestCaseRunResult.Failure, "err", "EXEC"),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            int count = await tracker.GetSameCategoryFailureCount(TestTestCaseId);

            Assert.Equal(0, count);
        }

        [Fact]
        public async Task GetSameCategoryFailureCount_NoCategory_Returns0()
        {
            var data = new List<TestCaseRunHistoryEntity>
            {
                MakeRun(1, 0, TestCaseRunResult.Failure, "err", "NONE"),
                MakeRun(2, 1, TestCaseRunResult.Failure, "err", "NONE"),
                MakeRun(3, 2, TestCaseRunResult.Failure, "err", "NONE"),
            };
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(data));

            int count = await tracker.GetSameCategoryFailureCount(TestTestCaseId);

            Assert.Equal(0, count);
        }

        [Fact]
        public async Task GetSameCategoryFailureCount_EmptyHistory_Returns0()
        {
            var tracker = new CaseHealthTracker(new StubRunHistoryBLL(new List<TestCaseRunHistoryEntity>()));

            int count = await tracker.GetSameCategoryFailureCount(TestTestCaseId);

            Assert.Equal(0, count);
        }

        #endregion

        #region Helpers

        /// <summary>
        /// Creates a TestCaseRunHistoryEntity for testing.
        /// <paramref name="minutesAgo"/> controls recency: 0 = most recent.
        /// </summary>
        private static TestCaseRunHistoryEntity MakeRun(
            int id,
            int minutesAgo,
            TestCaseRunResult result,
            string postResult = null,
            string failureCategory = "EXEC")
        {
            return new TestCaseRunHistoryEntity
            {
                Id = id,
                TestCaseId = TestTestCaseId,
                RunResult = result,
                PostResult = postResult,
                FailureCategory = failureCategory,
                BaseModifyTime = BaseTime.AddMinutes(-minutesAgo)
            };
        }

        /// <summary>
        /// Stub subclass of TestCaseRunHistoryEntityBLL.
        /// Both GetList and SaveForm are virtual in the base class, so we can
        /// override them to return canned data without a DB connection.
        /// This avoids the need for a mocking framework (Moq).
        /// </summary>
        internal class StubRunHistoryBLL : TestCaseRunHistoryEntityBLL
        {
            private readonly List<TestCaseRunHistoryEntity> _data;
            public List<TestCaseRunHistoryEntity> SavedEntities { get; } = new List<TestCaseRunHistoryEntity>();

            public StubRunHistoryBLL(IEnumerable<TestCaseRunHistoryEntity> data)
            {
                _data = data.ToList();
            }

            public override Task<TData<List<TestCaseRunHistoryEntity>>> GetList(TestCaseRunHistoryParam param)
            {
                var result = new TData<List<TestCaseRunHistoryEntity>>
                {
                    Data = _data.ToList(), // return a copy so tests can't mutate the stub's internal list
                    Total = _data.Count,
                    Tag = 1
                };
                return Task.FromResult(result);
            }

            public override Task<TData<string>> SaveForm(TestCaseRunHistoryEntity entity)
            {
                SavedEntities.Add(entity);
                return Task.FromResult(new TData<string>
                {
                    Data = entity.Id?.ToString() ?? string.Empty,
                    Tag = 1
                });
            }
        }

        #endregion
    }
}
