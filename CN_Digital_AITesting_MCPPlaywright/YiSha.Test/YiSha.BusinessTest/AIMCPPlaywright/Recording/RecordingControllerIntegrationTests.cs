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
    /// Interactive Case Recorder 端到端集成测试（Task 10，spec §3.2 / §4）。
    ///
    /// 直接构造 RecordingCoordinator + RecordingWaiter 两个核心服务，
    /// 模拟前端 60s 轮询 + OrchestratorStepExecutor 录制分支的完整协作链路。
    /// RecordingController 是瘦委托层（仅做参数校验后转调 Coordinator），其行为
    /// 与 Coordinator 完全等价，因此本测试不引入 WebApi 项目依赖，直接测 Coordinator
    /// 即可覆盖 controller 的全部业务逻辑。
    ///
    /// 覆盖 5 个场景：
    ///   1. 失败触发：step 失败 → 进入 Recording → 模拟信号 → 获取录制步骤 → InsertRange
    ///   2. 主动暂停：_pauseRequested → 进入 Recording → 模拟信号 → 继续
    ///   3. 暂停 + 失败冲突：同时设置 _pauseRequested 和 step 失败 → 优先处理失败
    ///   4. 3 并发：3 个 runGuid 同时进入 Recording → 验证隔离
    ///   5. 超时：WaitAsync 超时 → 返回 false → 走 fail 逻辑
    ///
    /// Spec: interactive-case-recorder/spec.md §3.2 端到端流程图 / §4 ADDED Requirements
    /// </summary>
    [TestFixture]
    public class RecordingControllerIntegrationTests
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

        /// <summary>
        /// 等待指定数量的 WaitAsync 注册到 _waiters 字典。
        /// 避免 Task.Run 启动的 WaitAsync 尚未注册 TCS 时 StopAsync 就调用 SetSignal 导致信号丢失。
        /// 最多等待 2 秒（轮询 10ms），超时后放弃（测试自然失败）。
        /// </summary>
        private async Task WaitForWaitersRegisteredAsync(int expectedCount)
        {
            var deadline = DateTime.Now.AddSeconds(2);
            while (_waiter.WaitingCount < expectedCount && DateTime.Now < deadline)
            {
                await Task.Delay(10);
            }
        }

        /* ════════════════════════════════════════════════════════════════════
         * 场景 1：失败触发录制全链路
         * ════════════════════════════════════════════════════════════════════ */

        [Test]
        public async Task Scenario1_FailureTriggeredRecording_FullFlow()
        {
            /* 模拟 spec §3.2 流程：
             *   1. OrchestratorStepExecutor: step 3 失败 + _enableRecording
             *   2. 调 NotifyCasePausedAsync(runGuid, 3, "Element not found", "Failure")
             *   3. 调 WaitAsync 阻塞（在后台线程模拟）
             *   4. 前端 60s 轮询 GET /status → "Recording" → 弹窗
             *   5. 前端点"开始录制" → POST /start → "RecordingInProgress"
             *   6. 前端点"完成录制" → POST /stop（携带 steps）→ "RecordingCompleted" + SetSignal
             *   7. Orchestrator 收到信号 → GetRecordedStepsAsync → InsertRange 到 steps 列表
             *   8. 验证：状态 = RecordingCompleted，steps 已写入，TriggerType = Failure */

            const string runGuid = "run-A";

            // 1. Orchestrator: step 3 失败 → 进入 Recording 状态
            await _coordinator.NotifyCasePausedAsync(runGuid, 3, "Element not found", "Failure");

            // 2. 后台模拟 Orchestrator WaitAsync 阻塞等待
            var waitTask = Task.Run(async () =>
            {
                return await _waiter.WaitAsync(runGuid, TimeSpan.FromSeconds(5));
            });

            // 等待 WaitAsync 注册 TCS，避免 StopAsync 的 SetSignal 信号丢失（race condition）
            await WaitForWaitersRegisteredAsync(1);

            // 3. 前端轮询 GET /status → "Recording"（triggerType=Failure）
            var status = await _coordinator.GetStatusAsync(runGuid);
            status.Status.Should().Be(RecordingStatus.Recording);
            status.TriggerStepNo.Should().Be(3);
            status.TriggerReason.Should().Be("Element not found");
            status.TriggerType.Should().Be("Failure");

            // 4. 前端点"开始录制" → POST /start → RecordingInProgress
            var startOk = await _coordinator.StartAsync(runGuid);
            startOk.Should().BeTrue();

            // 5. 前端点"完成录制" → POST /stop（携带录制步骤）
            var recordedSteps = new List<RecordedStepItem>
            {
                new RecordedStepItem { StepNo = 1, Action = "Click 'Retry' button" },
                new RecordedStepItem { StepNo = 2, Action = "Fill 'Username' input with 'admin'", Parameter = "admin" }
            };
            _coordinator.SetRecordedSteps(runGuid, recordedSteps);
            var stopOk = await _coordinator.StopAsync(runGuid);
            stopOk.Should().BeTrue();

            // 6. Orchestrator 收到信号（waitTask 完成）
            var waitResult = await waitTask;
            waitResult.Should().BeTrue("录制完成后应唤醒等待线程");

            // 7. Orchestrator 获取录制步骤 → InsertRange
            var fetchedSteps = await _coordinator.GetRecordedStepsAsync(runGuid);
            fetchedSteps.Should().HaveCount(2);
            fetchedSteps[0].Action.Should().Be("Click 'Retry' button");
            fetchedSteps[1].Parameter.Should().Be("admin");

            // 8. 最终状态 = RecordingCompleted
            var finalStatus = await _coordinator.GetStatusAsync(runGuid);
            finalStatus.Status.Should().Be(RecordingStatus.RecordingCompleted);
        }

        /* ════════════════════════════════════════════════════════════════════
         * 场景 2：主动暂停录制全链路
         * ════════════════════════════════════════════════════════════════════ */

        [Test]
        public async Task Scenario2_UserPausedRecording_FullFlow()
        {
            /* v3.0 新增场景：
             *   1. 前端点"暂停" → POST /pause → _pauseRequested = true
             *   2. Orchestrator step 边界检查 IsPauseRequested → true
             *   3. ClearPauseRequest → NotifyCasePausedAsync(triggerType=Pause)
             *   4. WaitAsync 阻塞
             *   5. 前端轮询 → "Recording"（triggerType=Pause）
             *   6. 前端"开始录制" + "完成录制"
             *   7. 验证：TriggerType=Pause（前端弹窗显示"Case 已暂停"而非"Step N 失败"） */

            const string runGuid = "run-B";

            // 1. 前端点"暂停" → POST /pause
            await _coordinator.RequestPauseAsync(runGuid);

            // 2. Orchestrator step 边界检查 IsPauseRequested
            _waiter.IsPauseRequested(runGuid).Should().BeTrue("暂停信号已设置");

            // 3. Orchestrator 检测到暂停 → ClearPauseRequest + NotifyCasePausedAsync(triggerType=Pause)
            _waiter.ClearPauseRequest(runGuid);
            _waiter.IsPauseRequested(runGuid).Should().BeFalse("进入 Recording 后应清除暂停信号");
            await _coordinator.NotifyCasePausedAsync(runGuid, 5, "User paused", "Pause");

            // 4. 后台模拟 Orchestrator WaitAsync 阻塞
            var waitTask = Task.Run(async () =>
            {
                return await _waiter.WaitAsync(runGuid, TimeSpan.FromSeconds(5));
            });

            // 等待 WaitAsync 注册 TCS，避免 StopAsync 的 SetSignal 信号丢失（race condition）
            await WaitForWaitersRegisteredAsync(1);

            // 5. 前端轮询 GET /status → "Recording"（triggerType=Pause）
            var status = await _coordinator.GetStatusAsync(runGuid);
            status.Status.Should().Be(RecordingStatus.Recording);
            status.TriggerType.Should().Be("Pause");
            status.TriggerStepNo.Should().Be(5);
            status.TriggerReason.Should().Be("User paused");

            // 6. 前端"开始录制" + "完成录制"
            await _coordinator.StartAsync(runGuid);
            _coordinator.SetRecordedSteps(runGuid, new List<RecordedStepItem>
            {
                new RecordedStepItem { StepNo = 1, Action = "Click 'Continue' button" }
            });
            var stopOk = await _coordinator.StopAsync(runGuid);
            stopOk.Should().BeTrue();

            // 7. Orchestrator 收到信号
            var waitResult = await waitTask;
            waitResult.Should().BeTrue();

            // 8. 步骤已写入
            var steps = await _coordinator.GetRecordedStepsAsync(runGuid);
            steps.Should().HaveCount(1);
            steps[0].Action.Should().Be("Click 'Continue' button");
        }

        /* ════════════════════════════════════════════════════════════════════
         * 场景 3：暂停 + 失败冲突（优先处理失败）
         * ════════════════════════════════════════════════════════════════════ */

        [Test]
        public async Task Scenario3_PauseAndFailureConflict_FailureWins()
        {
            /* spec §4 User Pause Action / 暂停 + 失败同时发生 → 优先处理失败：
             *   1. 用户点暂停 → _pauseRequested = true
             *   2. 下一个 step 执行 → 失败
             *   3. OrchestratorStepExecutor 失败分支：
             *      - ClearPauseRequest (清掉暂停信号，避免后续重复触发)
             *      - NotifyCasePausedAsync(triggerType=Failure)
             *      - _isRecordingCompleted = true (阻止后续重复录制)
             *   4. 验证：triggerType = Failure（不是 Pause）
             *      前端弹窗应显示"Step N 失败"而非"Case 已暂停"
             *   5. 模拟第二次失败：_isRecordingCompleted=true 阻止再次进入录制 */

            const string runGuid = "run-C";

            // 1. 用户点暂停 → _pauseRequested = true
            await _coordinator.RequestPauseAsync(runGuid);
            _waiter.IsPauseRequested(runGuid).Should().BeTrue();

            // 2. 后台模拟 Orchestrator：step 边界检查 IsPauseRequested → 失败分支
            //    (实际代码中，step 边界检查在前，如果 IsPauseRequested=true 会先进入暂停分支。
            //     但 spec §4 暂停+失败同时发生时优先处理失败 — 这是指 step 执行失败后
            //     才发现 _pauseRequested=true 的情况。OrchestratorStepExecutor 失败分支
            //     显式调 ClearPauseRequest 来避免后续重复触发。)
            //
            //    模拟失败分支处理：
            _waiter.ClearPauseRequest(runGuid);  // ← 失败分支会清掉暂停信号
            _waiter.IsPauseRequested(runGuid).Should().BeFalse("失败分支已清除暂停信号");

            // 3. NotifyCasePausedAsync(triggerType=Failure)
            await _coordinator.NotifyCasePausedAsync(runGuid, 4, "Timeout waiting for element", "Failure");

            // 4. 验证：triggerType = Failure
            var status = await _coordinator.GetStatusAsync(runGuid);
            status.TriggerType.Should().Be("Failure", "失败优先于暂停");
            status.TriggerStepNo.Should().Be(4);
            status.TriggerReason.Should().Be("Timeout waiting for element");

            // 5. _isRecordingCompleted 模拟：一个 case 只能录制一次
            //    OrchestratorStepExecutor 在失败录制成功后会设 _isRecordingCompleted=true，
            //    后续失败不再进入录制分支。这里用 coordinator 状态验证：
            //    如果再次调 NotifyCasePausedAsync（模拟第二次失败），状态不应被覆盖（实际由
            //    OrchestratorStepExecutor 检查 _isRecordingCompleted 阻止二次进入）。
            //
            //    验证 coordinator 的状态机：状态从 Recording → RecordingInProgress → RecordingCompleted
            //    不会因为二次 NotifyCasePausedAsync 而回到 Recording。
            await _coordinator.StartAsync(runGuid);
            _coordinator.SetRecordedSteps(runGuid, new List<RecordedStepItem>
            {
                new RecordedStepItem { StepNo = 1, Action = "Click X" }
            });
            await _coordinator.StopAsync(runGuid);

            // 此时状态 = RecordingCompleted
            var completedStatus = await _coordinator.GetStatusAsync(runGuid);
            completedStatus.Status.Should().Be(RecordingStatus.RecordingCompleted);

            // 模拟二次 NotifyCasePausedAsync（实际代码会被 _isRecordingCompleted 阻止，这里验证
            // 即使调用了，状态也会从 RecordingCompleted 被改回 Recording，所以 Orchestrator 必须检查标志）
            await _coordinator.NotifyCasePausedAsync(runGuid, 7, "Another failure", "Failure");
            var afterSecondNotify = await _coordinator.GetStatusAsync(runGuid);
            // 这里仅验证 NotifyCasePausedAsync 的行为：它会覆盖状态。
            // 实际防护由 OrchestratorStepExecutor._isRecordingCompleted 提供。
            afterSecondNotify.Status.Should().Be(RecordingStatus.Recording);
            afterSecondNotify.TriggerStepNo.Should().Be(7);
        }

        /* ════════════════════════════════════════════════════════════════════
         * 场景 4：3 并发录制隔离
         * ════════════════════════════════════════════════════════════════════ */

        [Test]
        public async Task Scenario4_ThreeConcurrentRecordings_AreIsolated()
        {
            /* spec §3.5 / §4 Requirement: RecordingCoordinator Service — 3 并发录制
             *   - 3 个 runGuid 同时进入 Recording 状态
             *   - 各自独立等待信号，互不干扰
             *   - 只唤醒其中一个，其他两个仍处于 Recording 状态
             *   - 各自的 TriggerType / TriggerStepNo / RecordedSteps 互不污染 */

            const string runA = "run-A";
            const string runB = "run-B";
            const string runC = "run-C";

            // 1. 3 个 case 同时进入 Recording 状态（一个失败触发，两个主动暂停）
            await _coordinator.NotifyCasePausedAsync(runA, 3, "Element not found", "Failure");
            await _coordinator.NotifyCasePausedAsync(runB, 5, "User paused", "Pause");
            await _coordinator.NotifyCasePausedAsync(runC, 2, "User paused", "Pause");

            // 2. 3 个 Orchestrator 同时 WaitAsync 阻塞
            var waitA = Task.Run(() => _waiter.WaitAsync(runA, TimeSpan.FromSeconds(5)));
            var waitB = Task.Run(() => _waiter.WaitAsync(runB, TimeSpan.FromSeconds(5)));
            var waitC = Task.Run(() => _waiter.WaitAsync(runC, TimeSpan.FromSeconds(5)));

            // 等待 3 个 WaitAsync 都注册 TCS，避免 StopAsync 的 SetSignal 信号丢失（race condition）
            await WaitForWaitersRegisteredAsync(3);

            // 3. 各自的状态互不污染
            var statusA = await _coordinator.GetStatusAsync(runA);
            var statusB = await _coordinator.GetStatusAsync(runB);
            var statusC = await _coordinator.GetStatusAsync(runC);

            statusA.TriggerType.Should().Be("Failure");
            statusA.TriggerStepNo.Should().Be(3);
            statusB.TriggerType.Should().Be("Pause");
            statusB.TriggerStepNo.Should().Be(5);
            statusC.TriggerType.Should().Be("Pause");
            statusC.TriggerStepNo.Should().Be(2);

            // 4. 只完成 runB 的录制（前端 start + stop）
            await _coordinator.StartAsync(runB);
            _coordinator.SetRecordedSteps(runB, new List<RecordedStepItem>
            {
                new RecordedStepItem { StepNo = 1, Action = "Click 'Resume' button" }
            });
            await _coordinator.StopAsync(runB);

            // 5. runB 收到信号，runA/runC 仍阻塞
            var bResult = await waitB;
            bResult.Should().BeTrue();

            // 6. runB 状态 = RecordingCompleted，runA/runC 仍为 Recording
            var finalStatusA = await _coordinator.GetStatusAsync(runA);
            var finalStatusB = await _coordinator.GetStatusAsync(runB);
            var finalStatusC = await _coordinator.GetStatusAsync(runC);

            finalStatusA.Status.Should().Be(RecordingStatus.Recording);
            finalStatusB.Status.Should().Be(RecordingStatus.RecordingCompleted);
            finalStatusC.Status.Should().Be(RecordingStatus.Recording);

            // 7. runB 的录制步骤可获取，runA/runC 暂无步骤
            var stepsB = await _coordinator.GetRecordedStepsAsync(runB);
            stepsB.Should().HaveCount(1);
            stepsB[0].Action.Should().Be("Click 'Resume' button");

            var stepsA = await _coordinator.GetRecordedStepsAsync(runA);
            stepsA.Should().BeEmpty();

            // 8. 清理：唤醒 runA/runC 的等待（避免泄漏）
            _waiter.SetSignal(runA, false);
            _waiter.SetSignal(runC, false);
            var aResult = await waitA;
            var cResult = await waitC;
            aResult.Should().BeFalse();
            cResult.Should().BeFalse();
        }

        /* ════════════════════════════════════════════════════════════════════
         * 场景 5：录制超时 → 走 fail 逻辑
         * ════════════════════════════════════════════════════════════════════ */

        [Test]
        public async Task Scenario5_RecordingTimeout_ReturnsFalseAndFallsBackToFail()
        {
            /* spec §4 / §8: WaitAsync 30 分钟未收到信号 → 返回 false → 走 fail 逻辑
             *   1. step 失败 → 进入 Recording 状态
             *   2. WaitAsync(超时 = 200ms) → 阻塞
             *   3. 前端不响应（用户离开 / 网络断开）
             *   4. 超时 → WaitAsync 返回 false
             *   5. OrchestratorStepExecutor 走原 fail 逻辑（标记后续 skipped + break）
             *   6. 验证：状态仍为 Recording（未升级到 RecordingCompleted） */

            const string runGuid = "run-A";

            // 1. step 失败 → 进入 Recording 状态
            await _coordinator.NotifyCasePausedAsync(runGuid, 7, "Element not found", "Failure");

            // 2. WaitAsync 超时（用 200ms 模拟 30min 超时）
            var waitResult = await _waiter.WaitAsync(runGuid, TimeSpan.FromMilliseconds(200));

            // 3. 验证：超时返回 false
            waitResult.Should().BeFalse("超时应返回 false，让 Orchestrator 走 fail 逻辑");

            // 4. 状态仍为 Recording（未升级到 RecordingCompleted）
            var status = await _coordinator.GetStatusAsync(runGuid);
            status.Status.Should().Be(RecordingStatus.Recording);
            status.TriggerType.Should().Be("Failure");

            // 5. 录制步骤为空（前端未提交）
            var steps = await _coordinator.GetRecordedStepsAsync(runGuid);
            steps.Should().BeEmpty();
        }

        /* ════════════════════════════════════════════════════════════════════
         * 边界场景：API 入参校验（模拟 controller 层的 null/empty 校验）
         * ════════════════════════════════════════════════════════════════════ */

        [Test]
        public async Task StartAsync_WithNullRunGuid_ShouldReturnFalse()
        {
            // 模拟 controller 层的 null/empty 校验：coordinator 也短路返回 false
            var ok = await _coordinator.StartAsync(null);
            ok.Should().BeFalse();
        }

        [Test]
        public async Task StartAsync_WithEmptyRunGuid_ShouldReturnFalse()
        {
            var ok = await _coordinator.StartAsync("");
            ok.Should().BeFalse();
        }

        [Test]
        public async Task StopAsync_WithoutStart_ShouldReturnFalse()
        {
            // 未进入 Recording 状态直接 stop → 失败
            var ok = await _coordinator.StopAsync("never-started");
            ok.Should().BeFalse();
        }

        [Test]
        public async Task GetStatusAsync_UnknownRunGuid_ShouldReturnNoneStatus()
        {
            var status = await _coordinator.GetStatusAsync("unknown-runGuid");
            status.Status.Should().Be(RecordingStatus.None);
        }

        [Test]
        public async Task StopAsync_WithSteps_PersistsStepsForLaterRetrieval()
        {
            /* 验证 POST /stop 携带 steps 时，steps 会被持久化到 coordinator，
             * 后续 GET /steps 能取回相同的步骤（Phase 2: MCP 转换后由前端回传）。 */
            const string runGuid = "run-A";
            await _coordinator.NotifyCasePausedAsync(runGuid, 1, "fail", "Failure");

            var stepsToSubmit = new List<RecordedStepItem>
            {
                new RecordedStepItem { StepNo = 1, Action = "Click 'Save' button" },
                new RecordedStepItem { StepNo = 2, Action = "Fill 'Email' input with 'a@b.com'", Parameter = "a@b.com" },
                new RecordedStepItem { StepNo = 3, Action = "Select 'Active' from 'Status' dropdown", Parameter = "Active" }
            };

            _coordinator.SetRecordedSteps(runGuid, stepsToSubmit);
            await _coordinator.StopAsync(runGuid);

            var fetched = await _coordinator.GetRecordedStepsAsync(runGuid);
            fetched.Should().HaveCount(3);
            fetched.Select(s => s.Action).Should()
                .ContainInOrder(
                    "Click 'Save' button",
                    "Fill 'Email' input with 'a@b.com'",
                    "Select 'Active' from 'Status' dropdown");
            fetched[1].Parameter.Should().Be("a@b.com");
            fetched[2].Parameter.Should().Be("Active");
        }

        [Test]
        public async Task FullFlow_PauseThenFailureInSameRun_PauseSignalClearedBeforeFailure()
        {
            /* 验证：用户暂停后，下一步失败 → 失败分支优先处理 + 清除暂停信号。
             * 这是 spec §4 暂停+失败冲突的核心：失败分支调用 ClearPauseRequest
             * 防止 case 进入 Recording 后再次被暂停信号干扰。 */
            const string runGuid = "run-A";

            // 用户暂停
            await _coordinator.RequestPauseAsync(runGuid);
            _waiter.IsPauseRequested(runGuid).Should().BeTrue();

            // 后台模拟 Orchestrator: step 执行 → 失败 → 失败分支
            // 失败分支首先 ClearPauseRequest（避免后续重复触发）
            _waiter.ClearPauseRequest(runGuid);
            _waiter.IsPauseRequested(runGuid).Should().BeFalse();

            // 然后进入 Recording 状态（triggerType=Failure）
            await _coordinator.NotifyCasePausedAsync(runGuid, 2, "Element not found", "Failure");

            // 验证：暂停信号已清除，triggerType = Failure
            var status = await _coordinator.GetStatusAsync(runGuid);
            status.TriggerType.Should().Be("Failure");
            _waiter.IsPauseRequested(runGuid).Should().BeFalse();
        }
    }
}
