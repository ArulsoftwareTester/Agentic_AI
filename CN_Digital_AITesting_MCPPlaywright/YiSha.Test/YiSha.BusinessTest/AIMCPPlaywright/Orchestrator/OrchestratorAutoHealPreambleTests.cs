using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// OrchestratorStepExecutor 的 autoheal preamble 逻辑单元测试。
    ///
    /// 背景：Step11 "Waiting time 5s" retry 时，autoheal 误注入"点击 .ant-select 展开下拉框"
    /// 前置脚本，破坏了页面状态，导致后续 Step12 在错误状态下误点 ant-btn-link 而非目标 Delete 按钮。
    ///
    /// 修复：将 IsWaitAction 扩展为 IsPassiveAction，覆盖 wait/verify/assert/scroll/navigate
    /// 等被动操作，对这类 step 跳过有副作用的 dropdown expand preamble，保留无副作用的等待类 preamble。
    /// </summary>
    [TestFixture]
    public class OrchestratorAutoHealPreambleTests
    {
        #region IsPassiveAction — 被动操作识别

        [TestCase("Wait 5s", Description = "纯等待，最常见的被动 step")]
        [TestCase("wait 5s", Description = "小写也应识别")]
        [TestCase("WAIT 10s", Description = "大写也应识别")]
        [TestCase("Waiting time 2 s", Description = "翻译 case 中的标准 wait step")]
        [TestCase("Wait for element to be visible", Description = "wait for 模式")]
        [TestCase("Waiting page load complete", Description = "waiting 开头")]
        public void IsPassiveAction_WaitActions_ShouldReturnTrue(string action)
        {
            OrchestratorStepExecutor.IsPassiveAction(action).Should().BeTrue(
                $"wait 类型 step 是被动操作，不应注入有副作用的 preamble");
        }

        [TestCase("Verify the table shows 3 rows", Description = "验证步骤不应有点击副作用")]
        [TestCase("verify that value equals 42", Description = "小写 verify")]
        [TestCase("Assert the button is disabled", Description = "断言步骤")]
        [TestCase("assert that count > 0", Description = "小写 assert")]
        public void IsPassiveAction_VerifyAssertActions_ShouldReturnTrue(string action)
        {
            OrchestratorStepExecutor.IsPassiveAction(action).Should().BeTrue(
                $"verify/assert 是纯验证步骤，注入点击会破坏被验证的状态");
        }

        [TestCase("Scroll down 200px", Description = "滚动操作不应触发 dropdown 点击")]
        [TestCase("Scroll to bottom of page", Description = "滚动到指定位置")]
        [TestCase("scroll up", Description = "小写 scroll")]
        public void IsPassiveAction_ScrollActions_ShouldReturnTrue(string action)
        {
            OrchestratorStepExecutor.IsPassiveAction(action).Should().BeTrue(
                $"scroll 是被动滚动操作，不应触发 dropdown 点击");
        }

        [TestCase("Navigate to https://example.com", Description = "导航步骤本身会切换页面")]
        [TestCase("navigate to user list page", Description = "小写 navigate")]
        public void IsPassiveAction_NavigateActions_ShouldReturnTrue(string action)
        {
            OrchestratorStepExecutor.IsPassiveAction(action).Should().BeTrue(
                $"navigate 会切换页面，前置点击无意义且可能误触发页面跳转");
        }

        [TestCase("Click the 'Delete' button", Description = "点击操作必须能注入 dropdown expand")]
        [TestCase("click submit", Description = "小写 click 应识别为主动操作")]
        [TestCase("Fill the form with name", Description = "fill 是主动操作")]
        [TestCase("Select option from dropdown", Description = "select 是主动操作")]
        [TestCase("Upload file", Description = "upload 是主动操作")]
        [TestCase("Toggle the switch", Description = "toggle 是主动操作")]
        public void IsPassiveAction_ActiveActions_ShouldReturnFalse(string action)
        {
            OrchestratorStepExecutor.IsPassiveAction(action).Should().BeFalse(
                $"主动操作 step 需要保留 dropdown expand preamble，因为可能正是要操作的目标元素");
        }

        [TestCase("Click and wait for response", Description = "复合动作以主动动词开头，不判为被动")]
        [TestCase("Fill form then verify", Description = "复合动作以 fill 开头，不判为被动")]
        public void IsPassiveAction_CompoundActions_StartingWithActiveVerb_ShouldReturnFalse(string action)
        {
            OrchestratorStepExecutor.IsPassiveAction(action).Should().BeFalse(
                $"复合动作以主动动词开头时，应按主动操作处理，保留 preamble");
        }

        [Test]
        public void IsPassiveAction_NullOrEmpty_ShouldReturnFalse()
        {
            OrchestratorStepExecutor.IsPassiveAction(null).Should().BeFalse();
            OrchestratorStepExecutor.IsPassiveAction("").Should().BeFalse();
            OrchestratorStepExecutor.IsPassiveAction("   ").Should().BeFalse(
                "纯空白字符串不应误判为被动操作");
        }

        [Test]
        public void IsPassiveAction_LeadingWhitespace_ShouldHandleGracefully()
        {
            OrchestratorStepExecutor.IsPassiveAction("  Wait 5s").Should().BeTrue(
                "前导空白应被 Trim 处理");
            OrchestratorStepExecutor.IsPassiveAction("\tWait 5s").Should().BeTrue();
        }

        #endregion

        #region BuildMandatoryPreambleFromAuditClue — dropdown expand 注入策略

        [Test]
        public void BuildPreamble_WaitStepWithDropdownClue_ShouldSkipDropdownExpand()
        {
            /* 这是修复的核心场景：Step11 "Waiting time 5s" 失败时 audit clue 建议"展开 dropdown"，
             * 但 wait step 不应有点击副作用，必须跳过 dropdown expand preamble。
             * 历史案例：曾因注入 .ant-select 点击破坏页面状态，导致后续 Step12 误点 ant-btn-link。 */
            string clue = "Framework=AntDesign (ant-select=6, ant-table=0) | " +
                          "WARNING: AntDesign dropdown closed — needs click to expand";

            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(
                clue, stepAction: "Waiting time 5s");

            preamble.Should().BeNull(
                "wait 类型 step 应跳过 dropdown expand preamble，且此 clue 中没有其他可用的被动 preamble");
        }

        [Test]
        public void BuildPreamble_ClickStepWithDropdownClue_ShouldInjectDropdownExpand()
        {
            /* 主动操作 step（如 click）应保留 dropdown expand preamble，
             * 因为目标元素可能确实在折叠的下拉框中。 */
            string clue = "Framework=AntDesign (ant-select=6, ant-table=0) | " +
                          "WARNING: AntDesign dropdown closed — needs click to expand";

            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(
                clue, stepAction: "Click the 'Submit' button");

            preamble.Should().NotBeNull("click step 应保留 dropdown expand preamble");
            preamble.Should().Contain("ant-select");
            preamble.Should().Contain("click to expand");
        }

        [TestCase("Verify the table contains 3 rows", Description = "verify step 不应注入 dropdown 点击")]
        [TestCase("Assert the button is visible", Description = "assert step 不应注入 dropdown 点击")]
        [TestCase("Scroll to bottom", Description = "scroll step 不应注入 dropdown 点击")]
        [TestCase("Navigate to dashboard", Description = "navigate step 不应注入 dropdown 点击")]
        public void BuildPreamble_PassiveStepsWithDropdownClue_ShouldSkipDropdownExpand(string action)
        {
            string clue = "AntDesign dropdown closed — needs click to expand";

            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(clue, action);

            preamble.Should().BeNull(
                $"被动 step '{action}' 应跳过有副作用的 dropdown expand preamble");
        }

        [Test]
        public void BuildPreamble_NullAction_ShouldInjectDropdownExpand()
        {
            /* 向后兼容：stepAction 为 null（旧调用路径）时，应保留原有行为 — 注入 dropdown expand。
             * 这保证未传入 stepAction 的调用点不会因修复而行为变化。 */
            string clue = "AntDesign dropdown closed — needs click to expand";

            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(clue, stepAction: null);

            preamble.Should().NotBeNull("null stepAction 应保留原有行为，注入 dropdown expand preamble");
            preamble.Should().Contain("ant-select");
        }

        #endregion

        #region BuildMandatoryPreambleFromAuditClue — 无副作用 preamble 保留策略

        [Test]
        public void BuildPreamble_WaitStepWithSkeletonClue_ShouldKeepSkeletonWait()
        {
            /* 无副作用的 preamble（如 wait_for_selector hidden）对 wait step 也是合理的，
             * 不应被跳过。skeleton 等待只是显式等待元素消失，不会破坏页面状态。 */
            string clue = "skeleton visible — page still loading";

            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(
                clue, stepAction: "Wait 5s");

            preamble.Should().NotBeNull("skeleton wait 是无副作用 preamble，对 wait step 也应保留");
            preamble.Should().Contain("skeleton");
            preamble.Should().Contain("state='hidden'");
            preamble.Should().NotContain("click", "不应有点击操作");
        }

        [Test]
        public void BuildPreamble_VerifyStepWithSpinnerClue_ShouldKeepSpinnerWait()
        {
            string clue = "spinner visible — loading in progress";

            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(
                clue, stepAction: "Verify the result is displayed");

            preamble.Should().NotBeNull("spinner wait 是无副作用 preamble，对 verify step 也应保留");
            preamble.Should().Contain("spinner");
            preamble.Should().Contain("state='hidden'");
        }

        [Test]
        public void BuildPreamble_ScrollStepWithNoTableClue_ShouldKeepTableWait()
        {
            /* table wait 是无副作用的等待，对所有 step 都合理。 */
            string clue = "no table found on page";

            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(
                clue, stepAction: "Scroll down to see more rows");

            preamble.Should().NotBeNull("table wait 是无副作用 preamble，对 scroll step 也应保留");
            preamble.Should().Contain("table");
            preamble.Should().Contain("state='visible'");
        }

        [Test]
        public void BuildPreamble_WaitStepWithMultipleClues_ShouldOnlyKeepSafePreambles()
        {
            /* 组合 clue：dropdown closed（有副作用） + skeleton visible（无副作用）。
             * 对 wait step 应只保留 skeleton wait，跳过 dropdown expand。 */
            string clue = "AntDesign dropdown closed — needs click to expand | skeleton visible";

            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(
                clue, stepAction: "Waiting time 3s");

            preamble.Should().NotBeNull("应保留无副作用的 skeleton wait preamble");
            preamble.Should().Contain("skeleton");
            preamble.Should().NotContain("ant-select", "应跳过有副作用的 dropdown expand");
            preamble.Should().NotContain("click to expand");
        }

        #endregion

        #region BuildMandatoryPreambleFromAuditClue — 边界场景

        [Test]
        public void BuildPreamble_NullClue_ShouldReturnNull()
        {
            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(null, "Click button");
            preamble.Should().BeNull();
        }

        [Test]
        public void BuildPreamble_EmptyClue_ShouldReturnNull()
        {
            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue("", "Click button");
            preamble.Should().BeNull();
        }

        [Test]
        public void BuildPreamble_NoMatchingClue_ShouldReturnNull()
        {
            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(
                "Some random clue without keywords", "Click button");
            preamble.Should().BeNull();
        }

        [Test]
        public void BuildPreamble_ElementPlusDropdownClue_ClickStep_ShouldInjectElSelect()
        {
            /* 验证 ElementPlus 框架的 dropdown expand preamble 在 click step 上正常工作。 */
            string clue = "ElementPlus dropdown closed — needs click to expand";

            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(
                clue, stepAction: "Click the 'Submit' button");

            preamble.Should().NotBeNull();
            preamble.Should().Contain("el-select");
            preamble.Should().NotContain("ant-select");
        }

        [Test]
        public void BuildPreamble_FluentUiDropdownClue_ClickStep_ShouldInjectMsDropdown()
        {
            /* 验证 FluentUI 框架的 dropdown expand preamble 在 click step 上正常工作。
             * preamble 中的选择器形如 ".ms-Dropdown, [class*=\"fui-Dropdown\"]"，应至少包含其一。 */
            string clue = "FluentUI ms-dropdown closed — needs click to expand";

            string preamble = OrchestratorStepExecutor.BuildMandatoryPreambleFromAuditClue(
                clue, stepAction: "Click the 'Submit' button");

            preamble.Should().NotBeNull();
            bool containsMsDropdown = preamble.Contains("ms-Dropdown");
            bool containsFuiDropdown = preamble.Contains("fui-Dropdown");
            (containsMsDropdown || containsFuiDropdown).Should().BeTrue(
                "FluentUI dropdown preamble 应包含 ms-Dropdown 或 fui-Dropdown 选择器之一");
        }

        #endregion
    }
}
