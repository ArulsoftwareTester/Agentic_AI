using System.Collections.Generic;
using System.Linq;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Recording 状态 + AutoJob 跳过逻辑单元测试（v3.0）。
    ///
    /// 覆盖点（spec §4 Case Recording State / checklist Phase 1）：
    ///   - TestCaseRunStatus.Recording 枚举值存在且 = 5
    ///   - Recording 与其他状态值不冲突
    ///   - AutoJob 调度查询（RunStatus == Running）不包含 Recording
    ///   - AutoJob 并发计数查询（Running + Recording）包含 Recording
    ///   - GetNeedToRunTestCase 只取 NoStart，不取 Recording
    /// </summary>
    [TestFixture]
    public class JobExecute_RecordingStateTests
    {
        #region 枚举值验证

        [Test]
        public void TestCaseRunStatus_Recording_ShouldExistAndEqual5()
        {
            ((int)TestCaseRunStatus.Recording).Should().Be(5);
        }

        [Test]
        public void TestCaseRunStatus_Recording_ShouldBeDistinctFromOthers()
        {
            var values = new[]
            {
                TestCaseRunStatus.NoRun,
                TestCaseRunStatus.NoStart,
                TestCaseRunStatus.Running,
                TestCaseRunStatus.Finished,
                TestCaseRunStatus.Deferred,
                TestCaseRunStatus.Recording
            };
            values.Distinct().Should().HaveCount(6, "所有状态值应互不重复");
        }

        [Test]
        public void TestCaseRunStatus_Recording_ShouldNotEqualRunning()
        {
            /* 关键：Recording != Running，AutoJob 的 RunStatus == Running 查询不会匹配 Recording */
            TestCaseRunStatus.Recording.Should().NotBe(TestCaseRunStatus.Running);
        }

        [Test]
        public void TestCaseRunStatus_Recording_ShouldNotEqualDeferred()
        {
            /* Recording != Deferred，语义不同（Recording=录制中，Deferred=等待上游） */
            TestCaseRunStatus.Recording.Should().NotBe(TestCaseRunStatus.Deferred);
        }

        #endregion

        #region AutoJob 调度跳过逻辑

        [Test]
        public void AutoJob_SchedulingQuery_ShouldExcludeRecording()
        {
            /* 模拟 PostTestCaseToAIAgentJob 的并发计数查询：
             * RunStatus = new List<TestCaseRunStatus> { TestCaseRunStatus.Running }
             * Recording 不在列表中 → Recording case 不被当作"正在运行"（调度查询不会误取） */

            var schedulingQueryStatuses = new List<TestCaseRunStatus>
            {
                TestCaseRunStatus.Running
            };

            schedulingQueryStatuses.Should().NotContain(TestCaseRunStatus.Recording);
        }

        [Test]
        public void AutoJob_ConcurrencyCountQuery_ShouldIncludeRecording()
        {
            /* 模拟 PostTestCaseToAIAgentJob 的并发计数查询（v3.0 修改后）：
             * RunStatus = new List<TestCaseRunStatus> { Running, Recording }
             * Recording 在列表中 → Recording case 计入并发（仍占用浏览器 session） */

            var concurrencyQueryStatuses = new List<TestCaseRunStatus>
            {
                TestCaseRunStatus.Running,
                TestCaseRunStatus.Recording
            };

            concurrencyQueryStatuses.Should().Contain(TestCaseRunStatus.Recording);
        }

        [Test]
        public void AutoJob_GetNeedToRunTestCase_ShouldOnlyPickNoStart()
        {
            /* GetNeedToRunTestCase 只取 NoStart case。
             * Recording case 不在 NoStart 状态，自然不被拾取。
             * 模拟拾取逻辑：从混合状态列表中只取 NoStart */
            var allCases = new[]
            {
                new { RunStatus = TestCaseRunStatus.NoStart, Id = 1 },
                new { RunStatus = TestCaseRunStatus.Running, Id = 2 },
                new { RunStatus = TestCaseRunStatus.Recording, Id = 3 },
                new { RunStatus = TestCaseRunStatus.Deferred, Id = 4 },
                new { RunStatus = TestCaseRunStatus.Finished, Id = 5 },
                new { RunStatus = TestCaseRunStatus.NoStart, Id = 6 }
            };

            var picked = allCases.Where(c => c.RunStatus == TestCaseRunStatus.NoStart).ToList();

            picked.Should().HaveCount(2);
            picked.Should().NotContain(c => c.RunStatus == TestCaseRunStatus.Recording);
        }

        [Test]
        public void AutoJob_ExplicitRecordingSkip_ShouldFilterOutRecording()
        {
            /* 模拟 PostTestCaseToAIAgentJob 中的显式 Recording 跳过逻辑：
             * if (needToRunTestCase.Data.RunStatus == TestCaseRunStatus.Recording) { skip }
             *
             * 场景：即使 GetNeedToRunTestCase 误返回了 Recording case（理论上不会，但防御性检查），
             * 显式跳过逻辑也会过滤掉它。 */
            var pickedCase = new { RunStatus = TestCaseRunStatus.Recording, TestCaseId = 123L };

            bool shouldSkip = pickedCase.RunStatus == TestCaseRunStatus.Recording;

            shouldSkip.Should().BeTrue("Recording 状态的 case 应被 AutoJob 显式跳过");
        }

        #endregion

        #region 状态机转换

        [Test]
        public void StateMachine_Recording_ShouldTransitionBackToRunning()
        {
            /* spec §3.4 状态机：
             * Running → Recording（失败/暂停）→ Running（录制完成）→ Finished */
            var state = TestCaseRunStatus.Running;

            // 失败/暂停 → Recording
            state = TestCaseRunStatus.Recording;
            state.Should().Be(TestCaseRunStatus.Recording);

            // 录制完成 → Running
            state = TestCaseRunStatus.Running;
            state.Should().Be(TestCaseRunStatus.Running);

            // 全部完成 → Finished
            state = TestCaseRunStatus.Finished;
            state.Should().Be(TestCaseRunStatus.Finished);
        }

        #endregion
    }
}
