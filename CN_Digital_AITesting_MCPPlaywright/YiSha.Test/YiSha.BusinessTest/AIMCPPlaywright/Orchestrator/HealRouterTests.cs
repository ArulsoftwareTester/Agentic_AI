using System.Collections.Generic;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// HealRouter 单元测试。
    ///
    /// 覆盖点：
    ///   - 8 条分类规则的正向/反向测试
    ///   - 边界：null signal / null action / null errorMsg
    ///   - 规则优先级（规则 1 优先于规则 2/3/4）
    ///   - 通用按钮关键词识别（中英文）
    ///   - 导航菜单目标提取
    /// </summary>
    [TestFixture]
    public class HealRouterTests
    {
        #region 规则 1: modals 存在 + 通用按钮不在 form → LmslReRoute

        [Test]
        public void Classify_ModalWithConfirmButtonNotInForm_ShouldReturnLmslReRoute()
        {
            /* 场景：Step9 "点击 Confirm 按钮" 失败
             * 上一步 verify 采集到 HasModal=true，ModalButtons=[Confirm,Cancel]，FormButtons=[] */
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "Confirm", "Cancel" },
                HasForm = false,
                FormButtons = new List<string>()
            };

            var strategy = HealRouter.Classify(signal, "点击 Confirm 按钮", "Timeout 30000ms");

            strategy.Should().Be(HealStrategy.LmslReRoute,
                "modals 存在 + Confirm 是通用按钮 + Confirm 不在 form → 应路由到 modal context");
        }

        [Test]
        public void Classify_ModalWithCancelButtonNotInForm_ShouldReturnLmslReRoute()
        {
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "OK", "Cancel" },
                FormButtons = new List<string>()
            };

            var strategy = HealRouter.Classify(signal, "Click the Cancel button", "not visible");

            strategy.Should().Be(HealStrategy.LmslReRoute);
        }

        [Test]
        public void Classify_ModalWithChineseConfirmButton_ShouldReturnLmslReRoute()
        {
            /* 中文"确定"也是通用按钮 */
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "确定", "取消" },
                FormButtons = new List<string>()
            };

            var strategy = HealRouter.Classify(signal, "点击 确定 按钮", "Timeout");

            strategy.Should().Be(HealStrategy.LmslReRoute);
        }

        [Test]
        public void Classify_ModalExistsButButtonNotInFormOrModal_ShouldReturnLmslReRoute()
        {
            /* modals 存在但目标按钮既不在 form 也不在 modal（可能未采集到）
             * 倾向重路由尝试 modal context */
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "Close" }, /* 没有 Confirm */
                FormButtons = new List<string>()
            };

            var strategy = HealRouter.Classify(signal, "Click Confirm", "not found");

            strategy.Should().Be(HealStrategy.LmslReRoute,
                "modals 存在但按钮未采集到，应尝试 modal 路由");
        }

        [Test]
        public void Classify_ButtonInForm_ShouldNotReturnLmslReRoute()
        {
            /* Confirm 在 form 里 → 不是路由错误，可能只是状态问题 */
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "Close" },
                HasForm = true,
                FormButtons = new List<string> { "Confirm" }
            };

            var strategy = HealRouter.Classify(signal, "点击 Confirm 按钮", "not found");

            strategy.Should().NotBe(HealStrategy.LmslReRoute,
                "Confirm 在 form 里，不是路由错误");
        }

        [Test]
        public void Classify_NoModal_ShouldNotReturnLmslReRouteViaRule1()
        {
            /* 没有 modal → 规则 1 不触发 */
            var signal = new HealSignal
            {
                HasModal = false,
                ModalButtons = new List<string>(),
                FormButtons = new List<string>()
            };

            var strategy = HealRouter.Classify(signal, "点击 Confirm 按钮", "not found");

            strategy.Should().NotBe(HealStrategy.LmslReRoute);
        }

        #endregion

        #region 规则 2/3: dropdown 没展开 → AutoHealScript

        [Test]
        public void Classify_AntSelectClosed_ShouldReturnAutoHealScript()
        {
            /* AntDesign select 存在但 dropdown 未展开 */
            var signal = new HealSignal
            {
                AntSelectCount = 2,
                AntSelectDropdownOpenCount = 0
            };

            var strategy = HealRouter.Classify(signal, "Select option from dropdown", "timeout");

            strategy.Should().Be(HealStrategy.AutoHealScript,
                "ant-select 关闭 → 需要前置点击展开 dropdown");
        }

        [Test]
        public void Classify_AntSelectAlreadyOpen_ShouldNotReturnAutoHealScriptViaRule2()
        {
            /* dropdown 已展开 → 规则 2 不触发 */
            var signal = new HealSignal
            {
                AntSelectCount = 2,
                AntSelectDropdownOpenCount = 1
            };

            var strategy = HealRouter.Classify(signal, "Select option from dropdown", "timeout");

            strategy.Should().NotBe(HealStrategy.AutoHealScript);
        }

        [Test]
        public void Classify_ElSelectClosed_ShouldReturnAutoHealScript()
        {
            /* ElementPlus select 存在但 dropdown 未展开 */
            var signal = new HealSignal
            {
                ElSelectCount = 3,
                ElSelectDropdownOpenCount = 0
            };

            var strategy = HealRouter.Classify(signal, "选择下拉框选项", "timeout");

            strategy.Should().Be(HealStrategy.AutoHealScript);
        }

        #endregion

        #region 规则 4: skeleton 没消失 → AutoHealScript

        [Test]
        public void Classify_SkeletonVisible_ShouldReturnAutoHealScript()
        {
            var signal = new HealSignal
            {
                SkeletonCount = 3
            };

            var strategy = HealRouter.Classify(signal, "Click button after table loads", "not visible");

            strategy.Should().Be(HealStrategy.AutoHealScript,
                "skeleton 可见 → 需要等待 skeleton 消失");
        }

        #endregion

        #region 规则 5: spinner 加载中 → AutoHealScript

        [Test]
        public void Classify_SpinnerVisible_ShouldReturnAutoHealScript()
        {
            var signal = new HealSignal
            {
                SpinnerCount = 1
            };

            var strategy = HealRouter.Classify(signal, "Verify table content", "timeout");

            strategy.Should().Be(HealStrategy.AutoHealScript,
                "spinner 可见 → 需要等待 spinner 消失");
        }

        #endregion

        #region 规则 6: navigate 步骤 + 目标菜单不在 MenuItems → LmslReRoute

        [Test]
        public void Classify_NavigateToMissingMenu_ShouldReturnLmslReRoute()
        {
            /* 导航到 Jobs 但菜单里没有 Jobs */
            var signal = new HealSignal
            {
                MenuItems = new List<string> { "Dashboard", "Settings", "Users" }
            };

            var strategy = HealRouter.Classify(signal, "navigate to RECRUITMENT,Jobs", "not found");

            strategy.Should().Be(HealStrategy.LmslReRoute,
                "导航目标不在菜单项 → 可能菜单结构变化，需重路由");
        }

        [Test]
        public void Classify_NavigateToExistingMenu_ShouldNotReturnLmslReRouteViaRule6()
        {
            var signal = new HealSignal
            {
                MenuItems = new List<string> { "Dashboard", "Jobs", "Settings" }
            };

            var strategy = HealRouter.Classify(signal, "navigate to RECRUITMENT,Jobs", "not found");

            strategy.Should().NotBe(HealStrategy.LmslReRoute);
        }

        #endregion

        #region 规则 7: table_* 步骤 + 无表格 → AutoHealScript

        [Test]
        public void Classify_TableActionWithoutTable_ShouldReturnAutoHealScript()
        {
            var signal = new HealSignal
            {
                TableCount = 0
            };

            var strategy = HealRouter.Classify(signal, "verify_table_row_count equals 5", "not found");

            strategy.Should().Be(HealStrategy.AutoHealScript,
                "table 操作但无表格 → 可能表格未加载");
        }

        #endregion

        #region 规则 8: not-found/timeout + modals + 通用按钮 → LmslReRoute

        [Test]
        public void Classify_NotFoundWithModalAndGenericButton_ShouldReturnLmslReRoute()
        {
            /* modals 存在 + 通用按钮，但按钮匹配规则 1 的 inModal/inForm 判断未命中
             * 规则 8 兜底：not-found/timeout + modals + 通用按钮 → 仍倾向重路由 */
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string>(), /* modal 按钮未采集到 */
                FormButtons = new List<string>()
            };

            var strategy = HealRouter.Classify(signal, "点击 Confirm 按钮", "not found");

            strategy.Should().Be(HealStrategy.LmslReRoute);
        }

        #endregion

        #region 兜底：DefaultRetry

        [Test]
        public void Classify_NoRuleMatched_ShouldReturnDefaultRetry()
        {
            /* 所有规则都不命中 */
            var signal = new HealSignal
            {
                HasModal = false,
                HasForm = false,
                AntSelectCount = 0,
                ElSelectCount = 0,
                SkeletonCount = 0,
                SpinnerCount = 0,
                TableCount = 1,
                MenuItems = new List<string>()
            };

            var strategy = HealRouter.Classify(signal, "Click custom button", "not found");

            strategy.Should().Be(HealStrategy.DefaultRetry,
                "无规则匹配 → 兜底走 LLM 重新生成");
        }

        #endregion

        #region 边界：null 输入

        [Test]
        public void Classify_NullSignal_ShouldReturnDefaultRetry()
        {
            var strategy = HealRouter.Classify(null, "Click Confirm", "timeout");
            strategy.Should().Be(HealStrategy.DefaultRetry,
                "signal 为 null → 无法判断，走兜底");
        }

        [Test]
        public void Classify_NullAction_ShouldNotThrow()
        {
            var signal = new HealSignal { HasModal = true, ModalButtons = new List<string> { "Confirm" } };
            var act = () => HealRouter.Classify(signal, null, "error");
            act.Should().NotThrow();
        }

        [Test]
        public void Classify_NullErrorMsg_ShouldNotThrow()
        {
            var signal = new HealSignal { AntSelectCount = 2, AntSelectDropdownOpenCount = 0 };
            var act = () => HealRouter.Classify(signal, "Select option", null);
            act.Should().NotThrow();
        }

        [Test]
        public void Classify_AllNull_ShouldReturnDefaultRetry()
        {
            var strategy = HealRouter.Classify(null, null, null);
            strategy.Should().Be(HealStrategy.DefaultRetry);
        }

        #endregion

        #region 规则优先级

        [Test]
        public void Classify_Rule1Priority_OverRule2To5()
        {
            /* 同时满足规则 1（modals + 通用按钮）和规则 2（ant-select 关闭）
             * 规则 1 优先 → LmslReRoute */
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "Confirm" },
                FormButtons = new List<string>(),
                AntSelectCount = 2,
                AntSelectDropdownOpenCount = 0, /* 规则 2 也命中 */
                SkeletonCount = 1 /* 规则 4 也命中 */
            };

            var strategy = HealRouter.Classify(signal, "点击 Confirm 按钮", "timeout");

            strategy.Should().Be(HealStrategy.LmslReRoute,
                "规则 1（路由问题）优先于规则 2/4（状态问题）");
        }

        [Test]
        public void Classify_Rule2Priority_OverRule4()
        {
            /* 同时满足规则 2（ant-select 关闭）和规则 4（skeleton）
             * 规则 2 优先 → AutoHealScript（dropdown 展开） */
            var signal = new HealSignal
            {
                AntSelectCount = 1,
                AntSelectDropdownOpenCount = 0,
                SkeletonCount = 2
            };

            var strategy = HealRouter.Classify(signal, "Select option", "timeout");

            strategy.Should().Be(HealStrategy.AutoHealScript);
        }

        #endregion

        #region 通用按钮关键词识别

        [TestCase("点击 Confirm 按钮", "Confirm", Description = "中文步骤 + 英文按钮")]
        [TestCase("Click the Save button", "Save", Description = "英文步骤")]
        [TestCase("点击 确定", "确定", Description = "全中文")]
        [TestCase("Click OK to proceed", "OK", Description = "OK 是通用按钮")]
        [TestCase("submit the form", "submit", Description = "submit 是通用按钮")]
        [TestCase("Delete the record", "Delete", Description = "Delete 是通用按钮")]
        public void Classify_GenericButtonKeywords_ShouldTriggerRule1WhenModalExists(
            string action, string expectedButton)
        {
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { expectedButton },
                FormButtons = new List<string>()
            };

            var strategy = HealRouter.Classify(signal, action, "not found");
            strategy.Should().Be(HealStrategy.LmslReRoute,
                $"'{expectedButton}' 是通用按钮关键词，应触发 LmslReRoute");
        }

        [TestCase("Click the Refresh button", Description = "Refresh 不是通用按钮")]
        [TestCase("Click the Export button", Description = "Export 不是通用按钮")]
        [TestCase("输入用户名", Description = "非按钮操作")]
        public void Classify_NonGenericButton_ShouldNotTriggerRule1(string action)
        {
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "Refresh" },
                FormButtons = new List<string>()
            };

            var strategy = HealRouter.Classify(signal, action, "not found");
            strategy.Should().NotBe(HealStrategy.LmslReRoute,
                "非通用按钮不应触发规则 1");
        }

        #endregion
    }
}
