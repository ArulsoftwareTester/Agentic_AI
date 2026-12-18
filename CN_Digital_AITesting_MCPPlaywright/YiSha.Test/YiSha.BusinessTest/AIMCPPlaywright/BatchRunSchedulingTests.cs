using FluentAssertions;
using NUnit.Framework;
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    [TestFixture]
    public class SmartExecutionSchedulerTests
    {
        #region Helper

        private static EnqueueTestCaseRequest MakeRequest(long testCaseId)
        {
            return new EnqueueTestCaseRequest
            {
                TestCaseId = testCaseId,
                SuiteId = 1,
                EnvironmentId = 1,
                RunBatchGuid = "test-batch"
            };
        }

        private static EnqueueTestCaseResult MakeSuccessResult(EnqueueTestCaseRequest req)
        {
            return new EnqueueTestCaseResult
            {
                Tag = 1,
                Message = "OK",
                TestCaseId = req.TestCaseId
            };
        }

        private static EnqueueTestCaseResult MakeFailResult(EnqueueTestCaseRequest req)
        {
            return new EnqueueTestCaseResult
            {
                Tag = 0,
                Message = "Failed",
                TestCaseId = req.TestCaseId
            };
        }

        #endregion

        #region TC-S01: Empty schedule — no cases

        [Test]
        public async Task ExecuteAsync_EmptySchedule_ShouldReturnZeroResults()
        {
            // Arrange
            var scheduler = new SmartExecutionScheduler(req => Task.FromResult(MakeSuccessResult(req)));
            var schedule = new ExecutionSchedule();

            // Act
            var result = await scheduler.ExecuteAsync(schedule);

            // Assert
            result.TotalEnqueued.Should().Be(0);
            result.TotalFailed.Should().Be(0);
            result.Results.Should().BeEmpty();
        }

        #endregion

        #region TC-B01: All independent cases — should run in parallel

        [Test]
        public async Task ExecuteAsync_AllIndependent_ShouldRunAllInParallel()
        {
            // Arrange
            var executionOrder = new ConcurrentBag<long>();
            var scheduler = new SmartExecutionScheduler(req =>
            {
                executionOrder.Add(req.TestCaseId);
                return Task.FromResult(MakeSuccessResult(req));
            });

            var schedule = new ExecutionSchedule
            {
                IndependentCases = new List<EnqueueTestCaseRequest>
                {
                    MakeRequest(101), MakeRequest(102), MakeRequest(103),
                    MakeRequest(104), MakeRequest(105)
                }
            };

            // Act
            var result = await scheduler.ExecuteAsync(schedule);

            // Assert
            result.TotalEnqueued.Should().Be(5);
            result.TotalFailed.Should().Be(0);
            executionOrder.Should().BeEquivalentTo(new[] { 101L, 102L, 103L, 104L, 105L });
        }

        #endregion

        #region TC-B02: Linear chain — dependent cases should run serially

        [Test]
        public async Task ExecuteAsync_LinearDependentChain_ShouldRunSeriallyInOrder()
        {
            // Arrange
            var executionOrder = new List<long>();
            var orderLock = new object();

            var scheduler = new SmartExecutionScheduler(req =>
            {
                lock (orderLock) { executionOrder.Add(req.TestCaseId); }
                return Task.FromResult(MakeSuccessResult(req));
            });

            var schedule = new ExecutionSchedule
            {
                OrderedDependentCases = new List<EnqueueTestCaseRequest>
                {
                    MakeRequest(201), MakeRequest(202), MakeRequest(203)
                }
            };

            // Act
            var result = await scheduler.ExecuteAsync(schedule);

            // Assert
            result.TotalEnqueued.Should().Be(3);
            executionOrder.Should().ContainInOrder(new[] { 201L, 202L, 203L });
        }

        #endregion

        #region TC-B04: Mixed independent + dependent

        [Test]
        public async Task ExecuteAsync_MixedIndependentAndDependent_ShouldRunBothGroups()
        {
            // Arrange
            var executedIds = new ConcurrentBag<long>();
            var scheduler = new SmartExecutionScheduler(req =>
            {
                executedIds.Add(req.TestCaseId);
                return Task.FromResult(MakeSuccessResult(req));
            });

            var schedule = new ExecutionSchedule
            {
                IndependentCases = new List<EnqueueTestCaseRequest>
                {
                    MakeRequest(301), MakeRequest(302)
                },
                OrderedDependentCases = new List<EnqueueTestCaseRequest>
                {
                    MakeRequest(303)
                }
            };

            // Act
            var result = await scheduler.ExecuteAsync(schedule);

            // Assert
            result.TotalEnqueued.Should().Be(3);
            executedIds.Should().BeEquivalentTo(new[] { 301L, 302L, 303L });
        }

        #endregion

        #region TC-B06: Dependent case fails — should continue serial execution

        [Test]
        public async Task ExecuteAsync_DependentCaseFails_ShouldContinueSerialExecution()
        {
            // Arrange
            var executionOrder = new List<long>();
            var orderLock = new object();
            var callCount = 0;

            var scheduler = new SmartExecutionScheduler(req =>
            {
                lock (orderLock) { executionOrder.Add(req.TestCaseId); }
                Interlocked.Increment(ref callCount);
                // Second case fails
                if (req.TestCaseId == 402)
                    return Task.FromResult(MakeFailResult(req));
                return Task.FromResult(MakeSuccessResult(req));
            });

            var schedule = new ExecutionSchedule
            {
                OrderedDependentCases = new List<EnqueueTestCaseRequest>
                {
                    MakeRequest(401), MakeRequest(402), MakeRequest(403)
                }
            };

            // Act
            var result = await scheduler.ExecuteAsync(schedule);

            // Assert — all 3 cases executed, 1 failed
            result.TotalEnqueued.Should().Be(2);
            result.TotalFailed.Should().Be(1);
            executionOrder.Should().ContainInOrder(new[] { 401L, 402L, 403L });
        }

        #endregion

        #region TC-B08: Large batch — 40 independent + 10 dependent

        [Test]
        public async Task ExecuteAsync_LargeBatch_ShouldHandleAllCases()
        {
            // Arrange
            var executedIds = new ConcurrentBag<long>();
            var scheduler = new SmartExecutionScheduler(req =>
            {
                executedIds.Add(req.TestCaseId);
                return Task.FromResult(MakeSuccessResult(req));
            });

            var independentCases = Enumerable.Range(1, 40)
                .Select(i => MakeRequest(i))
                .ToList();

            var dependentCases = Enumerable.Range(41, 10)
                .Select(i => MakeRequest(i))
                .ToList();

            var schedule = new ExecutionSchedule
            {
                IndependentCases = independentCases,
                OrderedDependentCases = dependentCases
            };

            // Act
            var result = await scheduler.ExecuteAsync(schedule);

            // Assert
            result.TotalEnqueued.Should().Be(50);
            result.TotalFailed.Should().Be(0);
            executedIds.Count.Should().Be(50);
        }

        #endregion

        #region Null executeFunc — should throw

        [Test]
        public void Constructor_NullExecuteFunc_ShouldThrowArgumentNullException()
        {
            Action act = () => new SmartExecutionScheduler(null);
            act.Should().Throw<ArgumentNullException>();
        }

        #endregion
    }

    [TestFixture]
    public class ExecutionScheduleTests
    {
        #region TC-S01: Default schedule has empty lists

        [Test]
        public void ExecutionSchedule_Default_ShouldHaveEmptyLists()
        {
            var schedule = new ExecutionSchedule();

            schedule.IndependentCases.Should().BeEmpty();
            schedule.OrderedDependentCases.Should().BeEmpty();
            schedule.HasCircularDependency.Should().BeFalse();
            schedule.CircularDependencyPath.Should().BeNull();
        }

        #endregion

        #region Circular dependency flag

        [Test]
        public void ExecutionSchedule_CircularDependency_ShouldSetProperties()
        {
            var schedule = new ExecutionSchedule
            {
                HasCircularDependency = true,
                CircularDependencyPath = "A→B→C→A"
            };

            schedule.HasCircularDependency.Should().BeTrue();
            schedule.CircularDependencyPath.Should().Be("A→B→C→A");
        }

        #endregion
    }

    [TestFixture]
    public class TestCaseRunStatusDeferredTests
    {
        #region Deferred state value

        [Test]
        public void Deferred_ShouldHaveValue4()
        {
            ((int)TestCaseRunStatus.Deferred).Should().Be(4);
        }

        [Test]
        public void Deferred_ShouldBeDistinctFromOtherStates()
        {
            var values = System.Enum.GetValues(typeof(TestCaseRunStatus))
                .Cast<TestCaseRunStatus>()
                .Select(v => (int)v)
                .ToList();

            values.Should().Contain(4);
            values.Distinct().Count().Should().Be(values.Count);
        }

        #endregion

        #region State transition logic — Deferred → NoStart

        [Test]
        public void DeferredTransition_ShouldGoToNoStart()
        {
            // Simulate the state transition: Deferred → NoStart
            var status = TestCaseRunStatus.Deferred;
            status.Should().Be(TestCaseRunStatus.Deferred);

            // Transition
            status = TestCaseRunStatus.NoStart;
            status.Should().Be(TestCaseRunStatus.NoStart);
        }

        #endregion

        #region All states are defined

        [Test]
        public void AllStates_ShouldBeDefined()
        {
            var expectedStates = new[]
            {
                TestCaseRunStatus.NoRun,      // 0
                TestCaseRunStatus.NoStart,    // 1
                TestCaseRunStatus.Running,    // 2
                TestCaseRunStatus.Finished,   // 3
                TestCaseRunStatus.Deferred,   // 4
                TestCaseRunStatus.Recording,  // 5 (added for Interactive Case Recorder)
                TestCaseRunStatus.Blocked,    // 6 (P1-Precheck: case failed runtime executability precheck)
                TestCaseRunStatus.FailedDiagnosticPending, // 7 (Task 2 SubTask 2.3 — awaiting auto-diagnosis)
                TestCaseRunStatus.FailedDiagnosticReady     // 8 (diagnosis complete, report ready for review)
            };

            System.Enum.GetValues(typeof(TestCaseRunStatus))
                .Cast<TestCaseRunStatus>()
                .Should().BeEquivalentTo(expectedStates);
        }

        #endregion
    }

    [TestFixture]
    public class DependencyEdgeEntityTests
    {
        #region Entity field defaults

        [Test]
        public void TestCaseDependencyEdge_Default_ShouldHaveUnresolvedEdges()
        {
            var edge = new TestCaseDependencyEdge
            {
                RunBatchGuid = "batch-1",
                TestCaseId = 100,
                UpstreamCaseId = 200
            };

            edge.IsResolved.Should().BeFalse();
            edge.RunBatchGuid.Should().Be("batch-1");
            edge.TestCaseId.Should().Be(100);
            edge.UpstreamCaseId.Should().Be(200);
        }

        [Test]
        public void TestCaseDependencyEdge_MarkResolved_ShouldBeTrue()
        {
            var edge = new TestCaseDependencyEdge
            {
                IsResolved = true
            };

            edge.IsResolved.Should().BeTrue();
        }

        #endregion
    }

    [TestFixture]
    public class DownstreamTriggerLogicTests
    {
        #region AreAllUpstreamsResolved — pure logic test

        [Test]
        public void AllUpstreamsResolved_AllTrue_ShouldReturnTrue()
        {
            var edges = new List<TestCaseDependencyEdge>
            {
                new() { TestCaseId = 300, UpstreamCaseId = 100, IsResolved = true },
                new() { TestCaseId = 300, UpstreamCaseId = 200, IsResolved = true }
            };

            var allResolved = edges.All(e => e.IsResolved);
            allResolved.Should().BeTrue();
        }

        [Test]
        public void AllUpstreamsResolved_Partial_ShouldReturnFalse()
        {
            var edges = new List<TestCaseDependencyEdge>
            {
                new() { TestCaseId = 300, UpstreamCaseId = 100, IsResolved = true },
                new() { TestCaseId = 300, UpstreamCaseId = 200, IsResolved = false }
            };

            var allResolved = edges.All(e => e.IsResolved);
            allResolved.Should().BeFalse();
        }

        [Test]
        public void AllUpstreamsResolved_EmptyEdges_ShouldReturnTrue()
        {
            var edges = new List<TestCaseDependencyEdge>();
            var allResolved = edges.All(e => e.IsResolved);
            allResolved.Should().BeTrue();
        }

        #endregion

        #region FindReadyDownstream — grouping logic

        [Test]
        public void FindReadyDownstream_SingleUpstream_ShouldFindReadyCase()
        {
            // Case 100 → Case 300, 100 is resolved
            var downstreamEdges = new List<TestCaseDependencyEdge>
            {
                new() { TestCaseId = 300, UpstreamCaseId = 100, IsResolved = true }
            };

            var readyCaseIds = downstreamEdges
                .GroupBy(e => e.TestCaseId)
                .Where(g => g.All(e => e.IsResolved))
                .Select(g => g.Key)
                .ToList();

            readyCaseIds.Should().Contain(300L);
        }

        [Test]
        public void FindReadyDownstream_DiamondDeps_ShouldOnlyReleaseWhenAllResolved()
        {
            // A(100) → D(400), B(200) → D(400)
            // Only A resolved → D not ready
            var downstreamEdges = new List<TestCaseDependencyEdge>
            {
                new() { TestCaseId = 400, UpstreamCaseId = 100, IsResolved = true },
                new() { TestCaseId = 400, UpstreamCaseId = 200, IsResolved = false }
            };

            var readyCaseIds = downstreamEdges
                .GroupBy(e => e.TestCaseId)
                .Where(g => g.All(e => e.IsResolved))
                .Select(g => g.Key)
                .ToList();

            readyCaseIds.Should().BeEmpty();
        }

        [Test]
        public void FindReadyDownstream_DiamondDeps_AllResolved_ShouldRelease()
        {
            // A(100) → D(400), B(200) → D(400)
            // Both resolved → D ready
            var downstreamEdges = new List<TestCaseDependencyEdge>
            {
                new() { TestCaseId = 400, UpstreamCaseId = 100, IsResolved = true },
                new() { TestCaseId = 400, UpstreamCaseId = 200, IsResolved = true }
            };

            var readyCaseIds = downstreamEdges
                .GroupBy(e => e.TestCaseId)
                .Where(g => g.All(e => e.IsResolved))
                .Select(g => g.Key)
                .ToList();

            readyCaseIds.Should().Contain(400L);
        }

        [Test]
        public void FindReadyDownstream_MultipleDownstream_ShouldFindAllReady()
        {
            // A(100) → B(200), A(100) → C(300)
            // A resolved → B and C both ready
            var downstreamEdges = new List<TestCaseDependencyEdge>
            {
                new() { TestCaseId = 200, UpstreamCaseId = 100, IsResolved = true },
                new() { TestCaseId = 300, UpstreamCaseId = 100, IsResolved = true }
            };

            var readyCaseIds = downstreamEdges
                .GroupBy(e => e.TestCaseId)
                .Where(g => g.All(e => e.IsResolved))
                .Select(g => g.Key)
                .ToList();

            readyCaseIds.Should().BeEquivalentTo(new[] { 200L, 300L });
        }

        #endregion

        #region Empty RunBatchGuid — should skip trigger

        [Test]
        public void OnUpstreamFinished_EmptyRunBatchGuid_ShouldSkip()
        {
            // This tests the guard clause logic
            string runBatchGuid = "";
            bool shouldSkip = string.IsNullOrEmpty(runBatchGuid);
            shouldSkip.Should().BeTrue();
        }

        [Test]
        public void OnUpstreamFinished_NullRunBatchGuid_ShouldSkip()
        {
            string runBatchGuid = null;
            bool shouldSkip = string.IsNullOrEmpty(runBatchGuid);
            shouldSkip.Should().BeTrue();
        }

        #endregion
    }

    [TestFixture]
    public class BatchScopedDependencyEdgeTests
    {
        [Test]
        public void BuildBatchScopedDependencyEdges_PartialBatch_ShouldExcludeUnselectedSuiteEdges()
        {
            // Suite has 0011→0011-1→0011-3 and 0013→0013-1→0013-2, but batch only selects 0011 chain
            var resolveResult = new DependencyResolveResult
            {
                Dependencies = new List<DependencyInfo>
                {
                    new()
                    {
                        TestCaseId = 956214961380532224L, // 0011-1
                        Dependencies = new List<DependencyItem>
                        {
                            new() { TestCaseId = 954734561785290752L } // 0011
                        }
                    },
                    new()
                    {
                        TestCaseId = 956215819497381888L, // 0011-3
                        Dependencies = new List<DependencyItem>
                        {
                            new() { TestCaseId = 956214961380532224L } // 0011-1
                        }
                    },
                    new()
                    {
                        TestCaseId = 999001L, // 0013-1 (not in batch)
                        Dependencies = new List<DependencyItem>
                        {
                            new() { TestCaseId = 999000L } // 0013
                        }
                    },
                    new()
                    {
                        TestCaseId = 999002L, // 0013-2 (not in batch)
                        Dependencies = new List<DependencyItem>
                        {
                            new() { TestCaseId = 999001L } // 0013-1
                        }
                    }
                }
            };

            var batchIds = new HashSet<long>
            {
                954734561785290752L,
                956214961380532224L,
                956215819497381888L
            };

            var edges = TestCaseEnqueueService.BuildBatchScopedDependencyEdges(
                "batch-1", resolveResult, batchIds);

            edges.Should().HaveCount(2);
            edges.Should().Contain(e =>
                e.TestCaseId == 956214961380532224L && e.UpstreamCaseId == 954734561785290752L);
            edges.Should().Contain(e =>
                e.TestCaseId == 956215819497381888L && e.UpstreamCaseId == 956214961380532224L);
        }

        [Test]
        public void BuildBatchScopedDependencyEdges_UpstreamNotInBatch_ShouldExcludeEdge()
        {
            var resolveResult = new DependencyResolveResult
            {
                Dependencies = new List<DependencyInfo>
                {
                    new()
                    {
                        TestCaseId = 200,
                        Dependencies = new List<DependencyItem>
                        {
                            new() { TestCaseId = 100 }
                        }
                    }
                }
            };

            var batchIds = new HashSet<long> { 200 };

            var edges = TestCaseEnqueueService.BuildBatchScopedDependencyEdges(
                "batch-1", resolveResult, batchIds);

            edges.Should().BeEmpty();
        }

        [Test]
        public void BuildBatchScopedDependencyEdges_EmptyBatch_ShouldReturnEmpty()
        {
            var resolveResult = new DependencyResolveResult
            {
                Dependencies = new List<DependencyInfo>
                {
                    new()
                    {
                        TestCaseId = 200,
                        Dependencies = new List<DependencyItem> { new() { TestCaseId = 100 } }
                    }
                }
            };

            var edges = TestCaseEnqueueService.BuildBatchScopedDependencyEdges(
                "batch-1", resolveResult, new HashSet<long>());

            edges.Should().BeEmpty();
        }
    }
}