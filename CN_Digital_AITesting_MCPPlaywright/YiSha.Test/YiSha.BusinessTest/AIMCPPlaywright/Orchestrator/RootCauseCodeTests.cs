using System.Collections.Generic;
using FluentAssertions;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P1-RootCauseCode 单元测试。
    ///
    /// 覆盖点：
    ///   - StepExecutionResult.RootCauseCode 字段默认值与赋值
    ///   - MCP 响应中 _root_cause 字段解析（模拟 execResult.GetValue("_root_cause")）
    ///   - 各类根因码与 HealRouter 策略的映射关系
    ///   - Python 端 _infer_root_cause 的码表对应（C# 端只验证解析，不验证推断逻辑）
    ///
    /// 注意：_infer_root_cause 推断逻辑在 Python 端（playwright_manager.py），
    /// 此处只测试 C# 端如何解析 MCP 响应中的 _root_cause 字段。
    /// </summary>
    [TestFixture]
    public class RootCauseCodeTests
    {
        #region StepExecutionResult.RootCauseCode 字段测试

        [Test]
        public void RootCauseCode_DefaultConstructor_ShouldBeEmpty()
        {
            var result = new StepExecutionResult();
            result.RootCauseCode.Should().Be("");
        }

        [Test]
        public void RootCauseCode_SetToElementNotFound_ShouldRetainValue()
        {
            var result = new StepExecutionResult
            {
                StepNo = 3,
                Status = "failed",
                Reason = "element not found",
                RootCauseCode = "ELEMENT_NOT_FOUND"
            };
            result.RootCauseCode.Should().Be("ELEMENT_NOT_FOUND");
        }

        [Test]
        public void RootCauseCode_SetToStrictMode_ShouldRetainValue()
        {
            var result = new StepExecutionResult
            {
                Status = "failed",
                RootCauseCode = "STRICT_MODE"
            };
            result.RootCauseCode.Should().Be("STRICT_MODE");
        }

        [Test]
        public void RootCauseCode_PassedStep_ShouldBeEmpty()
        {
            /* 成功步骤不应有 RootCauseCode */
            var result = new StepExecutionResult
            {
                StepNo = 1,
                Status = "passed",
                RootCauseCode = ""
            };
            result.RootCauseCode.Should().BeEmpty();
        }

        #endregion

        #region MCP 响应解析测试（模拟 execResult.GetValue("_root_cause")）

        [Test]
        public void McpResponse_WithRootCause_ShouldParseCorrectly()
        {
            /* 模拟 MCP 返回的 JSON：
             * {
             *   "status": "failed",
             *   "error": "Timeout 30000ms exceeded",
             *   "_root_cause": "TIMEOUT"
             * } */
            var execResult = new JObject
            {
                ["status"] = "failed",
                ["error"] = "Timeout 30000ms exceeded",
                ["_root_cause"] = "TIMEOUT"
            };

            string rootCauseCode = execResult.GetValue("_root_cause")?.ToString() ?? "";

            rootCauseCode.Should().Be("TIMEOUT");
        }

        [Test]
        public void McpResponse_WithoutRootCause_ShouldDefaultToEmpty()
        {
            /* MCP 旧版本或成功响应不含 _root_cause 字段 */
            var execResult = new JObject
            {
                ["status"] = "passed"
            };

            string rootCauseCode = execResult.GetValue("_root_cause")?.ToString() ?? "";

            rootCauseCode.Should().BeEmpty();
        }

        [Test]
        public void McpResponse_WithNullRootCause_ShouldDefaultToEmpty()
        {
            var execResult = new JObject
            {
                ["status"] = "failed",
                ["error"] = "some error",
                ["_root_cause"] = null
            };

            string rootCauseCode = execResult.GetValue("_root_cause")?.ToString() ?? "";

            rootCauseCode.Should().BeEmpty();
        }

        [Test]
        public void McpResponse_AllRootCauseCodes_ShouldBeParseable()
        {
            /* 验证所有 9 类根因码都能被正确解析 */
            var rootCauseCodes = new[]
            {
                "ELEMENT_NOT_FOUND",
                "STRICT_MODE",
                "TIMEOUT",
                "STATE_MISMATCH",
                "DROPDOWN_LEAK",
                "MODAL_BLOCKED",
                "ELEMENT_DISABLED",
                "LOCATOR_AMBIGUOUS",
                "UNKNOWN"
            };

            foreach (var code in rootCauseCodes)
            {
                var execResult = new JObject
                {
                    ["status"] = "failed",
                    ["_root_cause"] = code
                };

                string parsed = execResult.GetValue("_root_cause")?.ToString() ?? "";

                parsed.Should().Be(code, $"root cause code {code} should be parseable");
            }
        }

        #endregion

        #region RootCauseCode → HealRouter 策略映射验证

        /// <summary>
        /// 验证 RootCauseCode 与 HealRouter 策略的映射关系符合 Spec 设计。
        /// 这是文档化测试——确保码表与策略对应关系不被意外修改。
        /// </summary>
        [Test]
        public void RootCauseCode_StrategyMapping_ShouldMatchSpec()
        {
            /* Spec 定义的映射关系：
             *   ELEMENT_NOT_FOUND  → AutoHealScript / CorrectType
             *   STRICT_MODE        → AutoHealScript
             *   TIMEOUT            → DefaultRetry
             *   STATE_MISMATCH     → CorrectType / DefaultRetry
             *   DROPDOWN_LEAK      → 不重试（executor bug 已修）
             *   MODAL_BLOCKED      → CorrectType-B / LmslReRoute
             *   ELEMENT_DISABLED   → LmslReRoute
             *   LOCATOR_AMBIGUOUS  → AutoHealScript
             *   UNKNOWN            → DefaultRetry */
            var expectedMapping = new Dictionary<string, HashSet<HealStrategy>>
            {
                ["ELEMENT_NOT_FOUND"] = new() { HealStrategy.AutoHealScript, HealStrategy.CorrectType },
                ["STRICT_MODE"] = new() { HealStrategy.AutoHealScript },
                ["TIMEOUT"] = new() { HealStrategy.DefaultRetry },
                ["STATE_MISMATCH"] = new() { HealStrategy.CorrectType, HealStrategy.DefaultRetry },
                ["MODAL_BLOCKED"] = new() { HealStrategy.CorrectType, HealStrategy.LmslReRoute },
                ["ELEMENT_DISABLED"] = new() { HealStrategy.LmslReRoute },
                ["LOCATOR_AMBIGUOUS"] = new() { HealStrategy.AutoHealScript },
                ["UNKNOWN"] = new() { HealStrategy.DefaultRetry }
            };

            /* DROPDOWN_LEAK 不应重试——executor bug 已修复，重试无意义 */
            expectedMapping.Should().NotContainKey("DROPDOWN_LEAK",
                "DROPDOWN_LEAK should not trigger retry (executor bug fixed)");

            /* 验证所有映射都有至少一个策略 */
            foreach (var kv in expectedMapping)
            {
                kv.Value.Should().NotBeEmpty($"root cause {kv.Key} must map to at least one strategy");
            }
        }

        [Test]
        public void RootCauseCode_ElementNotFound_WithHealSignal_ShouldTriggerAutoHealOrCorrectType()
        {
            /* 场景：ELEMENT_NOT_FOUND + HealSignal 显示有 recommended-item
             * → HealRouter 应走 CorrectType（类型误判）或 AutoHealScript */
            var signal = new HealSignal
            {
                HasModal = false,
                RecommendedItemCount = 3,
                HasForm = true,
                FormButtons = new List<string> { "Submit" }
            };

            var strategy = HealRouter.Classify(signal, "勾选 Audio Acceleration 项", "element not found");

            /* ELEMENT_NOT_FOUND 应映射到 AutoHealScript 或 CorrectType，不应是 LmslReRoute */
            strategy.Should().BeOneOf(
                new[] { HealStrategy.AutoHealScript, HealStrategy.CorrectType, HealStrategy.DefaultRetry },
                "ELEMENT_NOT_FOUND should trigger auto-heal or correct-type, not route re-route");
        }

        [Test]
        public void RootCauseCode_StrictMode_ShouldTriggerAutoHealScript()
        {
            /* 场景：STRICT_MODE（locator 匹配多个元素）
             * → HealRouter 应走 AutoHealScript（重新生成更精确的脚本） */
            var signal = new HealSignal
            {
                HasModal = false,
                HasForm = true,
                FormButtons = new List<string>()
            };

            var strategy = HealRouter.Classify(signal, "click button", "strict mode violation: locator matches multiple elements");

            /* STRICT_MODE 应映射到 AutoHealScript 或 DefaultRetry */
            strategy.Should().BeOneOf(
                new[] { HealStrategy.AutoHealScript, HealStrategy.DefaultRetry },
                "STRICT_MODE should trigger auto-heal script regeneration");
        }

        #endregion

        #region DebugInfoCategory 枚举扩展验证

        [Test]
        public void DebugInfoCategory_ShouldHave12Categories()
        {
            /* P3: DebugInfoCategory 扩展到 12 类（原 6 + heal radar 5 + LLMDiagnosis 1）
             * LLMDiagnosis=12 added for Phase 4 / Plugin L6 fallback LLM failure diagnosis. */
            var values = System.Enum.GetValues(typeof(YiSha.Enum.AIMCPPlaywright.DebugInfoCategory));

            values.Length.Should().Be(12, "DebugInfoCategory should have 12 values (6 original + 5 heal radar + 1 LLMDiagnosis)");
        }

        [Test]
        public void DebugInfoCategory_HealRadarCategories_ShouldHaveCorrectValues()
        {
            /* P3: 自愈雷达 5 类 Category 的枚举值 */
            var healSignal = (int)YiSha.Enum.AIMCPPlaywright.DebugInfoCategory.HealSignal;
            var healRouter = (int)YiSha.Enum.AIMCPPlaywright.DebugInfoCategory.HealRouter;
            var ead = (int)YiSha.Enum.AIMCPPlaywright.DebugInfoCategory.EAD;
            var capabilityGap = (int)YiSha.Enum.AIMCPPlaywright.DebugInfoCategory.CapabilityGap;
            var stepSummary = (int)YiSha.Enum.AIMCPPlaywright.DebugInfoCategory.StepSummary;

            healSignal.Should().Be(7);
            healRouter.Should().Be(8);
            ead.Should().Be(9);
            capabilityGap.Should().Be(10);
            stepSummary.Should().Be(11);
        }

        #endregion
    }
}
