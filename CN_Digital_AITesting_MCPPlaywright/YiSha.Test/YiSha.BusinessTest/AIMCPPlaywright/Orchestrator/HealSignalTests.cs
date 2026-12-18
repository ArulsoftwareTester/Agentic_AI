using System;
using FluentAssertions;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// HealSignal 单元测试。
    ///
    /// 覆盖点：
    ///   - ExtractFromAuditSummary 从 audit_dom summary 正确解析字段
    ///   - 边界：null summary / 缺字段 / intune_framework_counts 兼容
    ///   - ToDiagString 输出格式
    /// </summary>
    [TestFixture]
    public class HealSignalTests
    {
        #region ExtractFromAuditSummary — 正常场景

        [Test]
        public void ExtractFromAuditSummary_Null_ShouldReturnNull()
        {
            /* null summary 不应抛异常 */
            var signal = HealSignal.ExtractFromAuditSummary(null);
            signal.Should().BeNull();
        }

        [Test]
        public void ExtractFromAuditSummary_EmptyObject_ShouldReturnDefaultSignal()
        {
            /* 空 JSON 对象不应抛异常，返回默认值 */
            var summary = new JObject();
            var signal = HealSignal.ExtractFromAuditSummary(summary);

            signal.Should().NotBeNull();
            signal.HasModal.Should().BeFalse();
            signal.HasForm.Should().BeFalse();
            signal.AntSelectCount.Should().Be(0);
            signal.PageUrl.Should().BeEmpty();
        }

        [Test]
        public void ExtractFromAuditSummary_WithPageUrl_ShouldParseUrl()
        {
            var summary = new JObject
            {
                ["page_info"] = new JObject { ["url"] = "https://flow.centific.com/tms/termBase" }
            };

            var signal = HealSignal.ExtractFromAuditSummary(summary);

            signal.Should().NotBeNull();
            signal.PageUrl.Should().Be("https://flow.centific.com/tms/termBase");
        }

        [Test]
        public void ExtractFromAuditSummary_WithSelectors_ShouldParseCounts()
        {
            var summary = new JObject
            {
                ["page_info"] = new JObject { ["url"] = "https://example.com" },
                ["selectors"] = new JObject
                {
                    ["ant-select"] = 3,
                    ["ant-select-dropdown"] = 1,
                    ["el-select"] = 0,
                    ["el-select-dropdown"] = 0,
                    ["skeleton-box"] = 2,
                    ["ms-Spinner"] = 1,
                    ["ant-table"] = 1,
                    ["el-table"] = 0,
                    ["ms-DetailsList"] = 0,
                    ["pro-list-table"] = 0
                }
            };

            var signal = HealSignal.ExtractFromAuditSummary(summary);

            signal.Should().NotBeNull();
            signal.AntSelectCount.Should().Be(3);
            signal.AntSelectDropdownOpenCount.Should().Be(1);
            signal.ElSelectCount.Should().Be(0);
            signal.ElSelectDropdownOpenCount.Should().Be(0);
            signal.SkeletonCount.Should().Be(2);
            signal.SpinnerCount.Should().Be(1);
            signal.TableCount.Should().Be(1); /* ant-table=1 + others=0 */
        }

        [Test]
        public void ExtractFromAuditSummary_WithModals_ShouldSetHasModalAndExtractButtons()
        {
            var summary = new JObject
            {
                ["page_info"] = new JObject { ["url"] = "https://example.com" },
                ["selectors"] = new JObject { ["ant-modal"] = 1 },
                ["modals"] = new JArray
                {
                    new JObject
                    {
                        ["selector"] = ".ant-modal-wrap",
                        ["buttons"] = new JArray
                        {
                            new JObject { ["text"] = "Confirm" },
                            new JObject { ["text"] = "Cancel" }
                        }
                    }
                }
            };

            var signal = HealSignal.ExtractFromAuditSummary(summary);

            signal.Should().NotBeNull();
            signal.HasModal.Should().BeTrue();
            signal.ModalButtons.Should().Contain(new[] { "Confirm", "Cancel" });
            signal.ModalButtons.Count.Should().Be(2);
        }

        [Test]
        public void ExtractFromAuditSummary_WithForms_ShouldSetHasFormAndExtractButtons()
        {
            var summary = new JObject
            {
                ["page_info"] = new JObject { ["url"] = "https://example.com" },
                ["selectors"] = new JObject(),
                ["forms"] = new JArray
                {
                    new JObject
                    {
                        ["buttons"] = new JArray
                        {
                            new JObject { ["text"] = "Save" },
                            new JObject { ["text"] = "Reset" }
                        }
                    }
                }
            };

            var signal = HealSignal.ExtractFromAuditSummary(summary);

            signal.Should().NotBeNull();
            signal.HasForm.Should().BeTrue();
            signal.FormButtons.Should().Contain(new[] { "Save", "Reset" });
        }

        [Test]
        public void ExtractFromAuditSummary_WithMenuItems_ShouldExtractTop10()
        {
            var menuArr = new JArray();
            for (int i = 0; i < 15; i++)
            {
                menuArr.Add(new JObject { ["text"] = $"Menu{i}" });
            }

            var summary = new JObject
            {
                ["page_info"] = new JObject { ["url"] = "" },
                ["selectors"] = new JObject(),
                ["menu_items"] = menuArr
            };

            var signal = HealSignal.ExtractFromAuditSummary(summary);

            signal.Should().NotBeNull();
            signal.MenuItems.Count.Should().Be(10); /* 截断到 10 */
            signal.MenuItems[0].Should().Be("Menu0");
            signal.MenuItems[9].Should().Be("Menu9");
        }

        [Test]
        public void ExtractFromAuditSummary_WithVisibleButtons_ShouldExtractTop20()
        {
            var btnArr = new JArray();
            for (int i = 0; i < 25; i++)
            {
                btnArr.Add(new JObject { ["text"] = $"Btn{i}" });
            }

            var summary = new JObject
            {
                ["page_info"] = new JObject { ["url"] = "" },
                ["selectors"] = new JObject(),
                ["buttons"] = btnArr
            };

            var signal = HealSignal.ExtractFromAuditSummary(summary);

            signal.Should().NotBeNull();
            signal.VisibleButtons.Count.Should().Be(20);
        }

        #endregion

        #region ExtractFromAuditSummary — intune_framework_counts 兼容

        [Test]
        public void ExtractFromAuditSummary_IntuneFrameworkCounts_ShouldFallbackToStaticCounts()
        {
            /* scan_engine 路径返回 intune_framework_counts.static_counts 而非 selectors */
            var summary = new JObject
            {
                ["page_info"] = new JObject { ["url"] = "https://intune.example.com" },
                ["intune_framework_counts"] = new JObject
                {
                    ["static_counts"] = new JObject
                    {
                        ["ant-select"] = 2,
                        ["ant-select-dropdown"] = 0,
                        ["skeleton-box"] = 1
                    }
                }
            };

            var signal = HealSignal.ExtractFromAuditSummary(summary);

            signal.Should().NotBeNull();
            signal.AntSelectCount.Should().Be(2);
            signal.AntSelectDropdownOpenCount.Should().Be(0);
            signal.SkeletonCount.Should().Be(1);
        }

        #endregion

        #region ExtractFromAuditSummary — 异常容错

        [Test]
        public void ExtractFromAuditSummary_MalformedSelectors_ShouldNotThrow()
        {
            /* selectors 是 string 而非 JObject，不应抛异常 */
            var summary = new JObject
            {
                ["page_info"] = new JObject { ["url"] = "" },
                ["selectors"] = "invalid_string"
            };

            var act = () => HealSignal.ExtractFromAuditSummary(summary);
            act.Should().NotThrow();
        }

        [Test]
        public void ExtractFromAuditSummary_ModalsWithMissingButtons_ShouldNotThrow()
        {
            var summary = new JObject
            {
                ["page_info"] = new JObject { ["url"] = "" },
                ["selectors"] = new JObject(),
                ["modals"] = new JArray
                {
                    new JObject { ["selector"] = ".ant-modal-wrap" } /* 没有 buttons 字段 */
                }
            };

            var signal = HealSignal.ExtractFromAuditSummary(summary);
            signal.Should().NotBeNull();
            signal.HasModal.Should().BeTrue();
            signal.ModalButtons.Should().BeEmpty();
        }

        #endregion

        #region ToDiagString

        [Test]
        public void ToDiagString_ShouldContainKeyFields()
        {
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new System.Collections.Generic.List<string> { "Confirm", "Cancel" },
                HasForm = true,
                AntSelectCount = 2,
                AntSelectDropdownOpenCount = 0,
                SkeletonCount = 1,
                TableCount = 1,
                PageUrl = "https://example.com/page"
            };

            var diag = signal.ToDiagString();

            diag.Should().Contain("HasModal=True");
            diag.Should().Contain("btns=2");
            diag.Should().Contain("HasForm=True");
            diag.Should().Contain("AntSelect=2/0");
            diag.Should().Contain("Skeleton=1");
            diag.Should().Contain("Table=1");
            diag.Should().Contain("Url=https://example.com/page");
        }

        [Test]
        public void ToDiagString_EmptySignal_ShouldNotThrow()
        {
            var signal = new HealSignal();
            var act = () => signal.ToDiagString();
            act.Should().NotThrow();
        }

        #endregion
    }
}
