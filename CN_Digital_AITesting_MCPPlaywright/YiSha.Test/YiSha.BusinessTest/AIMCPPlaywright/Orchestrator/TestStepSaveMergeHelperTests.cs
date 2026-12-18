using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    [TestFixture]
    public class TestStepSaveMergeHelperTests
    {
        [Test]
        public void MergeWithExisting_ShouldClearStaleColorValueWhenVerifyTextChanged()
        {
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new
                    {
                        step_no = 3,
                        action = "Verify active services display an 'Active' status badge (green color)",
                        expectation = "",
                        intent_hint = new
                        {
                            context = "table",
                            action = "verify",
                            target_type = "badge",
                            label = "Active",
                            value = "green"
                        }
                    }
                }
            }));

            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new
                    {
                        step_no = 3,
                        action = "Verify active services display an 'Active' status badge red color",
                        expectation = ""
                    }
                }
            }));

            var merged = TestStepSaveMergeHelper.MergeWithExisting(existing, incoming);
            var root = JObject.Parse(SecurityHelper.Base64Decoded(merged));
            var hint = root["steps"]?[0]?["intent_hint"] as JObject;

            hint.Should().NotBeNull();
            hint["value"].Should().BeNull();
            hint["label"]?.Value<string>().Should().Be("Active");
        }

        [Test]
        public void MergeWithExisting_ShouldPreserveLockedScript()
        {
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new
                    {
                        step_no = 1,
                        action = "Click Admin",
                        lockedStepScript = "base64script"
                    }
                }
            }));

            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new { step_no = 1, action = "Click Admin button" }
                }
            }));

            var merged = TestStepSaveMergeHelper.MergeWithExisting(existing, incoming);
            var root = JObject.Parse(SecurityHelper.Base64Decoded(merged));
            root["steps"]?[0]?["lockedStepScript"]?.Value<string>().Should().Be("base64script");
        }

        /// <summary>
        /// P-Fix-RecordIntentHint: when step text changes, record_intenthint must be
        /// cleared because the recorder produced it for the OLD action text.
        /// Stale recorder selectors (recorded_locator, container_anchor) would cause
        /// FastPath to use wrong element locators for the new action.
        /// </summary>
        [Test]
        public void MergeWithExisting_ShouldClearRecordIntentHintWhenStepTextChanged()
        {
            var recordHintJson = "{\"action\":\"click\",\"target\":{"
                + "\"semantic_locator\":{\"recorded_locator\":"
                + "{\"css_selector\":\"button.old\"}}}}";
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new
                    {
                        step_no = 2,
                        action = "Click 'Save' button",
                        expectation = "",
                        record_intenthint = recordHintJson
                    }
                }
            }));

            // Incoming: same step_no but DIFFERENT action text
            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new { step_no = 2, action = "Click 'Submit' button", expectation = "" }
                }
            }));

            var merged = TestStepSaveMergeHelper.MergeWithExisting(existing, incoming);
            var root = JObject.Parse(SecurityHelper.Base64Decoded(merged));

            // record_intenthint should be cleared (null/absent) because action text changed
            root["steps"]?[0]?["record_intenthint"].Should().BeNull(
                "record_intenthint must be cleared when step text changes — recorder data is stale");
        }

        /// <summary>
        /// P-Fix-RecordIntentHint: when step text is UNCHANGED, record_intenthint
        /// should be preserved (not cleared). The recorder data is still valid.
        /// </summary>
        [Test]
        public void MergeWithExisting_ShouldPreserveRecordIntentHintWhenStepTextUnchanged()
        {
            var recordHintJson = "{\"action\":\"click\",\"target\":{"
                + "\"semantic_locator\":{\"recorded_locator\":"
                + "{\"css_selector\":\"button.save\"}}}}";
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new
                    {
                        step_no = 2,
                        action = "Click 'Save' button",
                        expectation = "",
                        record_intenthint = recordHintJson
                    }
                }
            }));

            // Incoming: same step_no, SAME action text (just re-saving)
            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new { step_no = 2, action = "Click 'Save' button", expectation = "" }
                }
            }));

            var merged = TestStepSaveMergeHelper.MergeWithExisting(existing, incoming);
            var root = JObject.Parse(SecurityHelper.Base64Decoded(merged));

            // record_intenthint should be preserved because action text did not change
            var preserved = root["steps"]?[0]?["record_intenthint"]?.Value<string>();
            preserved.Should().NotBeNull(
                "record_intenthint must be preserved when step text is unchanged");
            preserved.Should().Contain("button.save");
        }

        /// <summary>
        /// P-Platform-Persist: existing 根的顶层 "platform" 键（执行路由标记）必须在合并后保留，
        /// 否则 UI 保存步骤会把 App 用例冲回 Web 路由。incoming 不含该键 → 保留 existing 值。
        /// </summary>
        [Test]
        public void MergeWithExisting_ShouldPreservePlatformWhenIncomingLacksIt()
        {
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "app",
                steps = new[]
                {
                    new { step_no = 1, action = "Click Admin", expectation = "" }
                }
            }));

            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new { step_no = 1, action = "Click Admin", expectation = "" }
                }
            }));

            var merged = TestStepSaveMergeHelper.MergeWithExisting(existing, incoming);
            var root = JObject.Parse(SecurityHelper.Base64Decoded(merged));
            root["platform"]?.Value<string>().Should().Be("app");
        }

        /// <summary>
        /// P-Platform-Persist: incoming 根已有 platform 键时以 incoming 优先（用户显式改平台
        /// 应生效），不保留 existing 旧值。
        /// </summary>
        [Test]
        public void MergeWithExisting_ShouldPreferIncomingPlatformWhenPresent()
        {
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "app",
                steps = new[]
                {
                    new { step_no = 1, action = "Click Admin", expectation = "" }
                }
            }));

            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "ios",
                steps = new[]
                {
                    new { step_no = 1, action = "Click Admin", expectation = "" }
                }
            }));

            var merged = TestStepSaveMergeHelper.MergeWithExisting(existing, incoming);
            var root = JObject.Parse(SecurityHelper.Base64Decoded(merged));
            root["platform"]?.Value<string>().Should().Be("ios");
        }

        /// <summary>
        /// P-Platform-Persist: 双方都无 platform 键时不得凭空注入（Web 用例保持无键，
        /// 与既有数据形态一致）。
        /// </summary>
        [Test]
        public void MergeWithExisting_ShouldNotInjectPlatformWhenNeitherSideHasIt()
        {
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new { step_no = 1, action = "Click Admin", expectation = "" }
                }
            }));

            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new { step_no = 1, action = "Click Admin", expectation = "" }
                }
            }));

            var merged = TestStepSaveMergeHelper.MergeWithExisting(existing, incoming);
            var root = JObject.Parse(SecurityHelper.Base64Decoded(merged));
            root["platform"].Should().BeNull("platform key must not be fabricated");
        }

        /// <summary>
        /// P-Fix-NoopSave: identical steps with different formatting / empty-string noise
        /// must compare equal so re-save from Run Standard does not bump BaseModifyTime.
        /// </summary>
        [Test]
        public void AreSemanticallyEqual_IgnoresFormattingEmptyStringsAndPropertyCase()
        {
            var a = SecurityHelper.Base64Encoded(
                "{\"platform\":\"app\",\"steps\":[{\"step_no\":1,\"action\":\"Click Admin\",\"expectation\":\"\",\"LockedStepScript\":\"\"}]}");
            var b = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "app",
                steps = new[]
                {
                    new
                    {
                        step_no = 1,
                        action = "Click Admin",
                        lockedStepScript = (string)null
                    }
                }
            }, Formatting.Indented));

            TestStepSaveMergeHelper.AreSemanticallyEqual(a, b).Should().BeTrue();
        }

        [Test]
        public void AreSemanticallyEqual_DetectsActionChange()
        {
            var a = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[] { new { step_no = 1, action = "Click Admin" } }
            }));
            var b = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[] { new { step_no = 1, action = "Click Save" } }
            }));

            TestStepSaveMergeHelper.AreSemanticallyEqual(a, b).Should().BeFalse();
        }

        [Test]
        public void AreSemanticallyEqual_DetectsPlatformChange()
        {
            var a = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "app",
                steps = new[] { new { step_no = 1, action = "Click Admin" } }
            }));
            var b = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "ios",
                steps = new[] { new { step_no = 1, action = "Click Admin" } }
            }));

            TestStepSaveMergeHelper.AreSemanticallyEqual(a, b).Should().BeFalse();
        }

        [Test]
        public void AreSemanticallyEqual_MergeRoundTrip_UnchangedSteps_EqualsOriginal()
        {
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "app",
                steps = new[]
                {
                    new
                    {
                        step_no = 1,
                        action = "Launch \"Outlook\" app",
                        expectation = "",
                        intent_hint = new { action = "navigate", target_type = "app", label = "Outlook" }
                    }
                }
            }));
            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new
                    {
                        step_no = 1,
                        action = "Launch \"Outlook\" app",
                        expectation = "",
                        screenshotUrl = "",
                        record_intenthint = "",
                        LockedStepScript = "",
                        McpToolCallName = ""
                    }
                }
            }));

            var merged = TestStepSaveMergeHelper.MergeWithExisting(existing, incoming);
            TestStepSaveMergeHelper.AreSemanticallyEqual(existing, merged).Should().BeTrue(
                "re-saving editor snapshot without step edits must be a semantic no-op");
        }

        [Test]
        public void TextFieldEquals_TreatsNullAndWhitespaceAsEmpty()
        {
            TestStepSaveMergeHelper.TextFieldEquals(null, "").Should().BeTrue();
            TestStepSaveMergeHelper.TextFieldEquals("  a  ", "a").Should().BeTrue();
            TestStepSaveMergeHelper.TextFieldEquals("a", "b").Should().BeFalse();
        }
    }
}
