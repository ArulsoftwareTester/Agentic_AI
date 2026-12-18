using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// RecordingCoordinator + RecordingWaiter 单元测试。
    ///
    /// 覆盖点（spec §4 RecordingCoordinator Service / checklist Phase 1）：
    ///   - StartAsync / StopAsync 状态转换
    ///   - RequestPauseAsync / IsPauseRequested / ClearPauseRequest 暂停信号
    ///   - GetStatusAsync 返回正确状态
    ///   - GetRecordedStepsAsync 返回录制步骤
    ///   - WaitAsync + SetSignal 信号同步
    ///   - WaitAsync 超时返回 false
    ///   - 3 并发录制隔离（按 runGuid）
    /// </summary>
    [TestFixture]
    public class RecordingCoordinatorTests
    {
        private RecordingWaiter _waiter;
        private RecordingCoordinator _coordinator;

        [SetUp]
        public void SetUp()
        {
            _waiter = new RecordingWaiter();
            _coordinator = new RecordingCoordinator(_waiter);
        }

        [TearDown]
        public void TearDown()
        {
            // 清理残余状态，避免测试间互相污染
            _coordinator.Clear("run-A");
            _coordinator.Clear("run-B");
            _coordinator.Clear("run-C");
        }

        #region StartAsync / StopAsync 状态转换

        [Test]
        public async Task StartAsync_ShouldSetStatusToRecordingInProgress()
        {
            var ok = await _coordinator.StartAsync("run-A");
            ok.Should().BeTrue();

            var status = await _coordinator.GetStatusAsync("run-A");
            status.Status.Should().Be(RecordingStatus.RecordingInProgress);
        }

        [Test]
        public async Task StopAsync_ShouldSetStatusToRecordingCompleted()
        {
            await _coordinator.StartAsync("run-A");
            var ok = await _coordinator.StopAsync("run-A");
            ok.Should().BeTrue();

            var status = await _coordinator.GetStatusAsync("run-A");
            status.Status.Should().Be(RecordingStatus.RecordingCompleted);
        }

        [Test]
        public async Task StopAsync_WithoutStart_ShouldReturnFalse()
        {
            var ok = await _coordinator.StopAsync("run-A");
            ok.Should().BeFalse();
        }

        [Test]
        public async Task StartAsync_NullRunGuid_ShouldReturnFalse()
        {
            var ok = await _coordinator.StartAsync(null);
            ok.Should().BeFalse();
        }

        #endregion

        #region NotifyCasePausedAsync + GetStatusAsync

        [Test]
        public async Task NotifyCasePausedAsync_ShouldRecordTriggerInfo()
        {
            await _coordinator.NotifyCasePausedAsync("run-A", 3, "Element not found", "Failure");

            var status = await _coordinator.GetStatusAsync("run-A");
            status.Status.Should().Be(RecordingStatus.Recording);
            status.TriggerStepNo.Should().Be(3);
            status.TriggerReason.Should().Be("Element not found");
            status.TriggerType.Should().Be("Failure");
        }

        [Test]
        public async Task NotifyCasePausedAsync_PauseTrigger_ShouldRecordPauseType()
        {
            await _coordinator.NotifyCasePausedAsync("run-A", 5, "User paused", "Pause");

            var status = await _coordinator.GetStatusAsync("run-A");
            status.TriggerType.Should().Be("Pause");
        }

        [Test]
        public async Task GetStatusAsync_UnknownRunGuid_ShouldReturnNone()
        {
            var status = await _coordinator.GetStatusAsync("unknown-run");
            status.Status.Should().Be(RecordingStatus.None);
        }

        #endregion

        #region GetRecordedStepsAsync + SetRecordedSteps

        [Test]
        public async Task SetRecordedSteps_ThenGet_ShouldReturnSameSteps()
        {
            await _coordinator.NotifyCasePausedAsync("run-A", 1, "test", "Failure");
            var steps = new List<RecordedStepItem>
            {
                new RecordedStepItem { StepNo = 1, Action = "Click 'Submit' button" },
                new RecordedStepItem { StepNo = 2, Action = "Fill 'Name' input with 'John'" }
            };
            _coordinator.SetRecordedSteps("run-A", steps);

            var result = await _coordinator.GetRecordedStepsAsync("run-A");
            result.Should().HaveCount(2);
            result[0].Action.Should().Be("Click 'Submit' button");
            result[1].Action.Should().Be("Fill 'Name' input with 'John'");
        }

        [Test]
        public async Task GetRecordedStepsAsync_UnknownRunGuid_ShouldReturnEmpty()
        {
            var result = await _coordinator.GetRecordedStepsAsync("unknown-run");
            result.Should().BeEmpty();
        }

        [Test]
        public async Task SetRecordedSteps_NullSteps_ShouldNotThrow()
        {
            await _coordinator.NotifyCasePausedAsync("run-A", 1, "test", "Failure");
            _coordinator.SetRecordedSteps("run-A", null);

            var result = await _coordinator.GetRecordedStepsAsync("run-A");
            result.Should().BeEmpty();
        }

        #endregion

        #region RequestPauseAsync / IsPauseRequested / ClearPauseRequest

        [Test]
        public async Task RequestPauseAsync_ShouldSetPauseFlag()
        {
            await _waiter.RequestPauseAsync("run-A");
            _waiter.IsPauseRequested("run-A").Should().BeTrue();
        }

        [Test]
        public void IsPauseRequested_NotRequested_ShouldReturnFalse()
        {
            _waiter.IsPauseRequested("run-A").Should().BeFalse();
        }

        [Test]
        public async Task ClearPauseRequest_ShouldRemoveFlag()
        {
            await _waiter.RequestPauseAsync("run-A");
            _waiter.ClearPauseRequest("run-A");
            _waiter.IsPauseRequested("run-A").Should().BeFalse();
        }

        [Test]
        public async Task RequestPauseAsync_NullRunGuid_ShouldNotThrow()
        {
            await _waiter.RequestPauseAsync(null);
            _waiter.IsPauseRequested(null).Should().BeFalse();
        }

        [Test]
        public async Task CoordinatorRequestPauseAsync_ShouldDelegateToWaiter()
        {
            await _coordinator.RequestPauseAsync("run-A");
            _waiter.IsPauseRequested("run-A").Should().BeTrue();
        }

        #endregion

        #region WaitAsync + SetSignal 信号同步

        [Test]
        public async Task WaitAsync_WithSignal_ShouldReturnTrue()
        {
            // 后台线程模拟用户"完成录制"
            _ = Task.Run(async () =>
            {
                await Task.Delay(100);
                _coordinator.SetRecordedSteps("run-A", new List<RecordedStepItem>
                {
                    new RecordedStepItem { StepNo = 1, Action = "Click button" }
                });
                await _coordinator.StopAsync("run-A");
            });

            // 先进入 Recording 状态
            await _coordinator.NotifyCasePausedAsync("run-A", 1, "test", "Failure");

            var result = await _waiter.WaitAsync("run-A", TimeSpan.FromSeconds(5));
            result.Should().BeTrue();
        }

        [Test]
        public async Task WaitAsync_Timeout_ShouldReturnFalse()
        {
            var result = await _waiter.WaitAsync("run-A", TimeSpan.FromMilliseconds(200));
            result.Should().BeFalse();
        }

        [Test]
        public async Task WaitAsync_NullRunGuid_ShouldReturnFalse()
        {
            var result = await _waiter.WaitAsync(null, TimeSpan.FromSeconds(1));
            result.Should().BeFalse();
        }

        [Test]
        public async Task SetSignal_WithoutWaiter_ShouldNotThrow()
        {
            // 没有等待线程时调 SetSignal，应安全返回
            _waiter.SetSignal("run-A", true);
            // 无异常即通过
            Assert.Pass();
        }

        [Test]
        public async Task Cancel_ShouldWakeWaiterWithFalse()
        {
            _ = Task.Run(async () =>
            {
                await Task.Delay(100);
                _waiter.Cancel("run-A");
            });

            var result = await _waiter.WaitAsync("run-A", TimeSpan.FromSeconds(5));
            result.Should().BeFalse();
        }

        #endregion

        #region 3 并发录制隔离

        [Test]
        public async Task ThreeConcurrentRecordings_ShouldBeIsolatedByRunGuid()
        {
            // 3 个 runGuid 同时进入 Recording 状态
            await _coordinator.NotifyCasePausedAsync("run-A", 1, "fail-A", "Failure");
            await _coordinator.NotifyCasePausedAsync("run-B", 2, "fail-B", "Failure");
            await _coordinator.NotifyCasePausedAsync("run-C", 3, "fail-C", "Failure");

            // 各自状态独立
            var statusA = await _coordinator.GetStatusAsync("run-A");
            var statusB = await _coordinator.GetStatusAsync("run-B");
            var statusC = await _coordinator.GetStatusAsync("run-C");

            statusA.Status.Should().Be(RecordingStatus.Recording);
            statusB.Status.Should().Be(RecordingStatus.Recording);
            statusC.Status.Should().Be(RecordingStatus.Recording);

            statusA.TriggerStepNo.Should().Be(1);
            statusB.TriggerStepNo.Should().Be(2);
            statusC.TriggerStepNo.Should().Be(3);

            // 只完成 A，B/C 仍为 Recording
            await _coordinator.StartAsync("run-A");
            await _coordinator.StopAsync("run-A");

            statusA = await _coordinator.GetStatusAsync("run-A");
            statusB = await _coordinator.GetStatusAsync("run-B");
            statusC = await _coordinator.GetStatusAsync("run-C");

            statusA.Status.Should().Be(RecordingStatus.RecordingCompleted);
            statusB.Status.Should().Be(RecordingStatus.Recording);
            statusC.Status.Should().Be(RecordingStatus.Recording);
        }

        [Test]
        public async Task ThreeConcurrentWaits_ShouldBeIndependentlySignaled()
        {
            // 3 个并发等待，各自独立唤醒
            var waitA = _waiter.WaitAsync("run-A", TimeSpan.FromSeconds(5));
            var waitB = _waiter.WaitAsync("run-B", TimeSpan.FromSeconds(5));
            var waitC = _waiter.WaitAsync("run-C", TimeSpan.FromSeconds(5));

            // 只唤醒 B
            _waiter.SetSignal("run-B", true);

            var bResult = await waitB;
            bResult.Should().BeTrue();

            // A 和 C 仍在等待，唤醒它们以避免泄漏
            _waiter.SetSignal("run-A", false);
            _waiter.SetSignal("run-C", false);

            var aResult = await waitA;
            var cResult = await waitC;
            aResult.Should().BeFalse();
            cResult.Should().BeFalse();
        }

        [Test]
        public async Task ThreeConcurrentPauseRequests_ShouldBeIsolated()
        {
            await _waiter.RequestPauseAsync("run-A");
            await _waiter.RequestPauseAsync("run-B");
            await _waiter.RequestPauseAsync("run-C");

            _waiter.IsPauseRequested("run-A").Should().BeTrue();
            _waiter.IsPauseRequested("run-B").Should().BeTrue();
            _waiter.IsPauseRequested("run-C").Should().BeTrue();

            // 只清除 B
            _waiter.ClearPauseRequest("run-B");

            _waiter.IsPauseRequested("run-A").Should().BeTrue();
            _waiter.IsPauseRequested("run-B").Should().BeFalse();
            _waiter.IsPauseRequested("run-C").Should().BeTrue();
        }

        #endregion

        #region Clear 清理

        [Test]
        public async Task Clear_ShouldRemoveStateAndPauseRequest()
        {
            await _coordinator.NotifyCasePausedAsync("run-A", 1, "test", "Failure");
            await _waiter.RequestPauseAsync("run-A");

            _coordinator.Clear("run-A");

            var status = await _coordinator.GetStatusAsync("run-A");
            status.Status.Should().Be(RecordingStatus.None);
            _waiter.IsPauseRequested("run-A").Should().BeFalse();
        }

        #endregion
    }
}
