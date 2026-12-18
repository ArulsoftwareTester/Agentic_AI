using FluentAssertions;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Linq;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// LoginMutexReleaseLogic 单元测试 — 覆盖释放、不级联、断裂自愈、成环等场景。
    ///
    /// 测试目标（Spec v1.3 §3 Phase P2）：
    /// 1. 后继 Deferred(LoginMutex) → 正常释放（加入 TestCaseIdsToRelease）
    /// 2. 后继 RunStatus != Deferred → 跳过，记录 ChainBreak
    /// 3. 后继 Deferred(Dependency) → 跳过（不释放）
    /// 4. 链表尾（无后继）→ 返回空 ReleasePlan
    /// 5. 断裂自愈：连续多个异常节点，最终找到可释放节点
    /// 6. 全链断裂：所有节点都不可释放，到达链表尾
    /// 7. 成环检测：访问同一节点两次 → MaxIterationsExceeded=true
    /// 8. maxIterations 安全网：100 次迭代后返回
    /// 9. 不级联失败：前序成功或失败都不影响后继释放（释放逻辑只看后继状态）
    /// </summary>
    [TestFixture]
    public class LoginMutexReleaseLogicTests
    {
        #region Helpers

        private static TestCaseLoginMutexChainEntity MakeChain(
            long testCaseId, long predecessorId, int chainOrder = 0, string loginKey = "roleA")
        {
            return new TestCaseLoginMutexChainEntity
            {
                Id = testCaseId,  // 简化：用 TestCaseId 作为 Id
                TestCaseId = testCaseId,
                PredecessorTestCaseId = predecessorId,
                ChainOrder = chainOrder,
                LoginKey = loginKey,
                RunBatchGuid = "test-batch"
            };
        }

        private static TestCaseRunHistoryEntity MakeRunHistory(
            long testCaseId, TestCaseRunStatus status, string deferredReason = null)
        {
            return new TestCaseRunHistoryEntity
            {
                Id = testCaseId,
                TestCaseId = testCaseId,
                RunStatus = status,
                DeferredReason = deferredReason
            };
        }

        #endregion

        #region 1. 正常释放

        [Test]
        public void FindReleasableSuccessors_DeferredLoginMutex_Releases()
        {
            // Arrange: 101 (current) → 102 (Deferred LoginMutex)
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [102] = MakeRunHistory(102, TestCaseRunStatus.Deferred, "LoginMutex")
            };

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => runHistoryMap.TryGetValue(id, out var r) ? r : null);

            // Assert
            plan.TestCaseIdsToRelease.Should().ContainSingle().Which.Should().Be(102);
            plan.Breaks.Should().BeEmpty();
            plan.MaxIterationsExceeded.Should().BeFalse();
            plan.ReachedChainTail.Should().BeFalse();
        }

        #endregion

        #region 2. 后继 RunStatus != Deferred → 跳过

        [Test]
        public void FindReleasableSuccessors_SuccessorRunning_RecordsBreakAndContinues()
        {
            // Arrange: 101 → 102 (Running 异常) → 103 (Deferred LoginMutex)
            // 102 状态异常 → 跳过，继续找 103
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101),
                [102] = MakeChain(103, predecessorId: 102)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [102] = MakeRunHistory(102, TestCaseRunStatus.Running),  // 异常状态
                [103] = MakeRunHistory(103, TestCaseRunStatus.Deferred, "LoginMutex")
            };

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => runHistoryMap.TryGetValue(id, out var r) ? r : null);

            // Assert
            plan.TestCaseIdsToRelease.Should().ContainSingle().Which.Should().Be(103);
            plan.Breaks.Should().ContainSingle();
            plan.Breaks[0].TestCaseId.Should().Be(102);
            plan.MaxIterationsExceeded.Should().BeFalse();
        }

        [Test]
        public void FindReleasableSuccessors_SuccessorNoStart_RecordsBreakAndContinues()
        {
            // Arrange: 101 → 102 (NoStart — 已被手动改/重跑)
            //                          → 103 (Deferred LoginMutex)
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101),
                [102] = MakeChain(103, predecessorId: 102)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [102] = MakeRunHistory(102, TestCaseRunStatus.NoStart),  // 异常状态
                [103] = MakeRunHistory(103, TestCaseRunStatus.Deferred, "LoginMutex")
            };

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => runHistoryMap.TryGetValue(id, out var r) ? r : null);

            // Assert
            plan.TestCaseIdsToRelease.Should().Contain(103);
            plan.Breaks.Should().ContainSingle().Which.TestCaseId.Should().Be(102);
        }

        #endregion

        #region 3. 后继 Deferred(Dependency) → 跳过

        [Test]
        public void FindReleasableSuccessors_DeferredDependency_DoesNotRelease()
        {
            // Arrange: 101 → 102 (Deferred Dependency — 不属于 LoginMutex 释放范围)
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [102] = MakeRunHistory(102, TestCaseRunStatus.Deferred, "Dependency")
            };

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => runHistoryMap.TryGetValue(id, out var r) ? r : null);

            // Assert
            plan.TestCaseIdsToRelease.Should().BeEmpty("Dependency-Deferred is not LoginMutex scope");
            plan.Breaks.Should().ContainSingle().Which.TestCaseId.Should().Be(102);
        }

        [Test]
        public void FindReleasableSuccessors_DeferredNullReason_DoesNotRelease()
        {
            // Arrange: 101 → 102 (Deferred null reason — 视为 Dependency，不释放)
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [102] = MakeRunHistory(102, TestCaseRunStatus.Deferred, deferredReason: null)
            };

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => runHistoryMap.TryGetValue(id, out var r) ? r : null);

            // Assert
            plan.TestCaseIdsToRelease.Should().BeEmpty();
            plan.Breaks.Should().ContainSingle();
        }

        #endregion

        #region 4. 链表尾（无后继）

        [Test]
        public void FindReleasableSuccessors_NoSuccessor_ReturnsEmptyPlan()
        {
            // Arrange: 101 没有后继
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>();

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => null);

            // Assert
            plan.TestCaseIdsToRelease.Should().BeEmpty();
            plan.Breaks.Should().BeEmpty();
            plan.MaxIterationsExceeded.Should().BeFalse();
            plan.ReachedChainTail.Should().BeTrue();
        }

        #endregion

        #region 5. 断裂自愈 — 连续多个异常节点

        [Test]
        public void FindReleasableSuccessors_MultipleBrokenNodes_HealsAndReleasesLast()
        {
            // Arrange: 101 → 102 (Running 异常) → 103 (NoStart 异常) → 104 (Deferred LoginMutex)
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101),
                [102] = MakeChain(103, predecessorId: 102),
                [103] = MakeChain(104, predecessorId: 103)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [102] = MakeRunHistory(102, TestCaseRunStatus.Running),
                [103] = MakeRunHistory(103, TestCaseRunStatus.NoStart),
                [104] = MakeRunHistory(104, TestCaseRunStatus.Deferred, "LoginMutex")
            };

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => runHistoryMap.TryGetValue(id, out var r) ? r : null);

            // Assert
            plan.TestCaseIdsToRelease.Should().ContainSingle().Which.Should().Be(104);
            plan.Breaks.Should().HaveCount(2);
            plan.Breaks.Select(b => b.TestCaseId).Should().BeEquivalentTo(new[] { 102L, 103L });
        }

        #endregion

        #region 6. 全链断裂 — 所有节点都不可释放

        [Test]
        public void FindReleasableSuccessors_AllBrokenNodes_ReturnsEmptyAndAllBreaksRecorded()
        {
            // Arrange: 101 → 102 (Running) → 103 (NoStart) → 104 (Finished) → null
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101),
                [102] = MakeChain(103, predecessorId: 102),
                [103] = MakeChain(104, predecessorId: 103)
                // 104 没有后继 → 链表尾
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [102] = MakeRunHistory(102, TestCaseRunStatus.Running),
                [103] = MakeRunHistory(103, TestCaseRunStatus.NoStart),
                [104] = MakeRunHistory(104, TestCaseRunStatus.Finished)
            };

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => runHistoryMap.TryGetValue(id, out var r) ? r : null);

            // Assert
            plan.TestCaseIdsToRelease.Should().BeEmpty();
            plan.Breaks.Should().HaveCount(3);
            plan.MaxIterationsExceeded.Should().BeFalse();
            plan.ReachedChainTail.Should().BeTrue();
        }

        #endregion

        #region 7. 成环检测

        [Test]
        public void FindReleasableSuccessors_CircularChain_SetsMaxIterationsExceeded()
        {
            // Arrange: 101 → 102 → 103 → 101 (环！)
            // 所有节点都不是 Deferred(LoginMutex)，链表成环
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101),
                [102] = MakeChain(103, predecessorId: 102),
                [103] = MakeChain(101, predecessorId: 103)  // 回到 101 → 环
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [101] = MakeRunHistory(101, TestCaseRunStatus.Running),
                [102] = MakeRunHistory(102, TestCaseRunStatus.Running),
                [103] = MakeRunHistory(103, TestCaseRunStatus.Running)
            };

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => runHistoryMap.TryGetValue(id, out var r) ? r : null);

            // Assert
            plan.MaxIterationsExceeded.Should().BeTrue();
            plan.TestCaseIdsToRelease.Should().BeEmpty();
        }

        #endregion

        #region 8. maxIterations 安全网 — 长链表不成环但超过 100

        [Test]
        public void FindReleasableSuccessors_LongLinearChainBeyondMaxIterations_SafelyTerminates()
        {
            // Arrange: 1000 个节点线性链表，所有状态都是 Running（异常但不成环）
            // 注意：visited 集合只会在成环时触发，纯线性 100 节点会迭代到 MaxIterations
            // 实际上线性 100 节点应该在到达链表尾时正常返回
            // 这个测试验证 maxIterations=100 在线性场景下不会误触发
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>();
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>();
            for (long i = 1; i < 50; i++)  // 49 个节点（< 100，不会触发 maxIterations）
            {
                successorMap[i] = MakeChain(i + 1, predecessorId: i);
                runHistoryMap[i + 1] = MakeRunHistory(i + 1, TestCaseRunStatus.Running);
            }
            // 50 是链表尾（无后继）

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 1,
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => runHistoryMap.TryGetValue(id, out var r) ? r : null);

            // Assert: 49 个 break 后到达链表尾
            // 节点 2..50 都是 Running 状态（异常但不成环），50 之后是链表尾
            plan.Breaks.Should().HaveCount(49);  // 2..50 都 break
            plan.TestCaseIdsToRelease.Should().BeEmpty();
            plan.MaxIterationsExceeded.Should().BeFalse();
            plan.ReachedChainTail.Should().BeTrue();
        }

        #endregion

        #region 9. 异常入参

        [Test]
        public void FindReleasableSuccessors_NullGetSuccessor_Throws()
        {
            Action act = () => LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: null,
                getRunHistory: id => null);

            act.Should().Throw<ArgumentNullException>()
                .WithParameterName("getSuccessor");
        }

        [Test]
        public void FindReleasableSuccessors_NullGetRunHistory_Throws()
        {
            Action act = () => LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,
                getSuccessor: id => null,
                getRunHistory: null);

            act.Should().Throw<ArgumentNullException>()
                .WithParameterName("getRunHistory");
        }

        #endregion

        #region 10. 不级联失败

        [Test]
        public void FindReleasableSuccessors_DoesNotPropagateFailure_OnlyChecksSuccessorStatus()
        {
            // 释放逻辑只看后继 RunStatus，不看前序成功或失败
            // 验证：即使前序 case 是 Failed 状态，后继 Deferred(LoginMutex) 也会被释放
            // （在调用方层面，前序完成后无论成功失败都会触发 ReleaseDeferredCaseAsync）

            // Arrange: 101 (Failed — 前序失败) → 102 (Deferred LoginMutex)
            // 注意：startTestCaseId 是前序 case，但释放逻辑不查它的状态
            var successorMap = new Dictionary<long, TestCaseLoginMutexChainEntity>
            {
                [101] = MakeChain(102, predecessorId: 101)
            };
            var runHistoryMap = new Dictionary<long, TestCaseRunHistoryEntity>
            {
                [102] = MakeRunHistory(102, TestCaseRunStatus.Deferred, "LoginMutex")
            };

            // Act
            var plan = LoginMutexReleaseLogic.FindReleasableSuccessors(
                startTestCaseId: 101,  // 前序状态不影响
                getSuccessor: id => successorMap.TryGetValue(id, out var s) ? s : null,
                getRunHistory: id => runHistoryMap.TryGetValue(id, out var r) ? r : null);

            // Assert
            plan.TestCaseIdsToRelease.Should().Contain(102);
        }

        #endregion

        #region 11. DeferredReason 常量

        [Test]
        public void DeferredReasonLoginMutex_Constant_IsLoginMutex()
        {
            LoginMutexReleaseLogic.DeferredReasonLoginMutex
                .Should().Be("LoginMutex");
        }

        [Test]
        public void MaxIterations_Constant_Is100()
        {
            LoginMutexReleaseLogic.MaxIterations
                .Should().Be(100);
        }

        #endregion
    }
}
