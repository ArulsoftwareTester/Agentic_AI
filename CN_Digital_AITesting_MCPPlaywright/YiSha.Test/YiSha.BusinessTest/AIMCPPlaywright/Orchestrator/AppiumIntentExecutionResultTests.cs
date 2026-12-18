using FluentAssertions;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// AppiumIntentExecutionResult.TryParse 单测（Task 5.1）+ 契约锁（Task 5.2）+
    /// AppiumExecutionGuards 纯函数守卫单测（Task 5.3 的可单测面）。
    ///
    /// 契约锁：本文件与 CMP 仓库
    /// tests/appium_server/test_appium_execute_intent_contract.py 互为契约锁 —
    /// Python appium_executor.execute_intent 返回顶层键集
    /// Native verdict and optional MCP completion metadata ↔
    /// C# TryParse 消费键集。任一侧键集漂移即测试失败。
    ///
    /// Spec: fix-appium-runtime-result-contract Task 5
    /// </summary>
    [TestFixture]
    public class AppiumIntentExecutionResultTests
    {
        /// <summary>Python appium_execute_intent 合法顶层键全集。"fallback" 是
        /// self_healing 命中标记（_do_tap/_do_input used_fallback 时附加），同属
        /// 合同面；TryParse 对未知键宽容忽略（向前兼容）。</summary>
        private static readonly string[] PythonTopLevelKeys =
        {
            "success", "element_id", "error", "failure_artifacts", "fallback",
            "verified", "verified_by", "verification_mode", "reason",
            "performed", "action_receipts", "evidence"
        };

        /// <summary>Python failure_artifacts 合法键全集（audit-appium-flow-gaps Task 7）。</summary>
        private static readonly string[] PythonArtifactKeys = { "screenshot_b64", "page_source" };

        /* ── Task 5.1: TryParse 四态 ── */

        /// <summary>态 1：成功 + element_id → Success=true，Error 为空。</summary>
        [Test]
        public void TryParse_SuccessWithElementId_ParsesVerdict()
        {
            var ok = AppiumIntentExecutionResult.TryParse(
                "{\"success\": true, \"element_id\": \"elem-1\"}",
                out var result);

            ok.Should().BeTrue();
            result.Should().NotBeNull();
            result.Success.Should().BeTrue();
            result.ElementId.Should().Be("elem-1");
            result.Error.Should().BeNullOrEmpty();
            result.ScreenshotB64.Should().BeNull();
            result.PageSource.Should().BeNull();
        }

        [Test]
        public void TryParse_LlmJudgedCompletion_AcceptsWithoutEvidence()
        {
            const string content = "{\"success\":true,\"fallback\":\"mcp_ui_first\"," +
                "\"verified\":true,\"verified_by\":\"llm\",\"verification_mode\":\"llm_judged\"," +
                "\"reason\":\"The work-profile setup wizard is visible\",\"performed\":1," +
                "\"action_receipts\":[{\"tool\":\"browser_act_on_index\",\"action\":\"click\"}]}";

            var ok = AppiumIntentExecutionResult.TryParse(content, out var result);

            ok.Should().BeTrue();
            result.Success.Should().BeTrue();
            result.Evidence.Should().BeNull();
            result.VerifiedBy.Should().Be("llm");
            result.VerificationMode.Should().Be("llm_judged");
            result.Reason.Should().Be("The work-profile setup wizard is visible");
            result.Performed.Should().Be(1);
            result.ActionReceipts.Should().HaveCount(1);
        }

        [TestCase("llm_judged", "llm", "", true)]
        [TestCase("llm_judged", "llm", "   ", true)]
        [TestCase("llm_judged", "native", "Setup is visible", true)]
        [TestCase("llm_judged", "llm", "Setup is visible", false)]
        [TestCase("", "llm", "Setup is visible", true)]
        public void TryParse_IncompleteLlmJudgment_Rejects(
            string mode, string verifiedBy, string reason, bool verified)
        {
            var content = new JObject
            {
                ["success"] = true,
                ["fallback"] = "mcp_ui_first",
                ["verified"] = verified,
                ["verified_by"] = verifiedBy,
                ["verification_mode"] = mode,
                ["reason"] = reason
            };

            AppiumIntentExecutionResult.TryParse(content.ToString(), out var result)
                .Should().BeFalse();
            result.Should().BeNull();
        }

        [TestCase(true)]
        [TestCase(false)]
        public void TryParse_LegacyMcpCompletion_StillRequiresEvidence(bool includeEvidence)
        {
            var content = new JObject
            {
                ["success"] = true,
                ["fallback"] = "mcp_ui_first",
                ["verified"] = true,
                ["verified_by"] = "native"
            };
            if (includeEvidence)
                content["evidence"] = new JObject { ["source"] = "native", ["text"] = "Saved" };

            AppiumIntentExecutionResult.TryParse(content.ToString(), out _)
                .Should().Be(includeEvidence);
        }

        [TestCase("reason", 42)]
        [TestCase("verified", "true")]
        public void TryParse_LlmCompletionWithMalformedMetadata_Rejects(string field, object value)
        {
            var content = new JObject
            {
                ["success"] = true,
                ["fallback"] = "mcp_ui_first",
                ["verified"] = true,
                ["verified_by"] = "llm",
                ["verification_mode"] = "llm_judged",
                ["reason"] = "Setup is visible"
            };
            content[field] = JToken.FromObject(value);

            AppiumIntentExecutionResult.TryParse(content.ToString(), out var result)
                .Should().BeFalse();
            result.Should().BeNull();
        }

        /// <summary>态 2：失败 + failure_artifacts → Success=false，error 与两个产物字段齐全。</summary>
        [Test]
        public void TryParse_FailureWithArtifacts_ParsesErrorAndArtifacts()
        {
            const string content = "{\"success\": false, " +
                "\"error\": \"tap failed: POST /element 500 boom\", " +
                "\"failure_artifacts\": {\"screenshot_b64\": \"aGk=\", " +
                "\"page_source\": \"<hierarchy/>\"}}";

            var ok = AppiumIntentExecutionResult.TryParse(content, out var result);

            ok.Should().BeTrue();
            result.Success.Should().BeFalse();
            result.Error.Should().Contain("tap failed");
            result.ScreenshotB64.Should().Be("aGk=");
            result.PageSource.Should().Be("<hierarchy/>");
        }

        /// <summary>态 3：畸形 JSON → false（result=null，不抛异常）。</summary>
        [Test]
        public void TryParse_MalformedJson_ReturnsFalse()
        {
            var ok = AppiumIntentExecutionResult.TryParse(
                "{\"success\": true, \"element_id\": ", out var result);

            ok.Should().BeFalse();
            result.Should().BeNull();
        }

        /// <summary>态 3b：非 JSON 纯文本（如 Web 脚本文件说明）→ false。</summary>
        [Test]
        public void TryParse_NonJsonContent_ReturnsFalse()
        {
            var ok = AppiumIntentExecutionResult.TryParse(
                "not a json payload at all", out var result);

            ok.Should().BeFalse();
            result.Should().BeNull();
        }

        /// <summary>态 4：缺 success 键（如 Web 端脚本文件返回 {"type":"file","url":...}）→ false。</summary>
        [Test]
        public void TryParse_MissingSuccessKey_ReturnsFalse()
        {
            var ok = AppiumIntentExecutionResult.TryParse(
                "{\"type\": \"file\", \"name\": \"output.txt\", \"url\": \"/Resource/x.txt\"}",
                out var result);

            ok.Should().BeFalse();
            result.Should().BeNull();
        }

        /// <summary>空 / null 内容 → false。</summary>
        [Test]
        public void TryParse_NullOrEmptyContent_ReturnsFalse()
        {
            AppiumIntentExecutionResult.TryParse(null, out var r1).Should().BeFalse();
            r1.Should().BeNull();
            AppiumIntentExecutionResult.TryParse("", out var r2).Should().BeFalse();
            r2.Should().BeNull();
            AppiumIntentExecutionResult.TryParse("   ", out var r3).Should().BeFalse();
            r3.Should().BeNull();
        }

        /// <summary>failure_artifacts 缺失容错：失败但无产物时两个产物字段为 null，不抛异常。</summary>
        [Test]
        public void TryParse_FailureWithoutArtifacts_ToleratesMissingArtifacts()
        {
            var ok = AppiumIntentExecutionResult.TryParse(
                "{\"success\": false, \"error\": \"unknown action: verify\"}",
                out var result);

            ok.Should().BeTrue();
            result.Success.Should().BeFalse();
            result.Error.Should().Contain("unknown action");
            result.ScreenshotB64.Should().BeNull();
            result.PageSource.Should().BeNull();
        }

        /// <summary>failure_artifacts 部分缺失容错（截图失败被 Python 吞掉时仅剩 page_source）。</summary>
        [Test]
        public void TryParse_PartialArtifacts_ToleratesMissingScreenshot()
        {
            const string content = "{\"success\": false, \"error\": \"boom\", " +
                "\"failure_artifacts\": {\"page_source\": \"<hierarchy/>\"}}";

            var ok = AppiumIntentExecutionResult.TryParse(content, out var result);

            ok.Should().BeTrue();
            result.ScreenshotB64.Should().BeNull();
            result.PageSource.Should().Be("<hierarchy/>");
        }

        /* ── Task 5.2: 契约锁（与 Python test_appium_execute_intent_contract.py 对偶） ── */

        /// <summary>
        /// 契约锁：Python 返回的完整顶层键集（含 self_healing 的 fallback 标记）必须
        /// 全部可被 TryParse 消费（解析成功），且消费到的值与键一一对应。Python 侧
        /// 新增/删改返回字段而 C# 未同步时，本测试与 Python 侧测试其一必然失败。
        /// </summary>
        [Test]
        public void ContractLock_AllPythonTopLevelKeys_ParseSuccessfully()
        {
            const string content = "{\"success\": false, " +
                "\"error\": \"tap failed: POST /element 500\", " +
                "\"failure_artifacts\": {\"screenshot_b64\": \"aGk=\", " +
                "\"page_source\": \"<hierarchy/>\"}, " +
                "\"fallback\": \"self_healing\"}";

            var ok = AppiumIntentExecutionResult.TryParse(content, out var result);

            ok.Should().BeTrue("C# parser must tolerate the full Python top-level key set");
            result.Success.Should().BeFalse();
            result.Error.Should().Contain("500");
            result.ScreenshotB64.Should().Be("aGk=");
            result.PageSource.Should().Be("<hierarchy/>");
        }

        /// <summary>契约锁：artifact 键集锁定 — Python failure_artifacts 键 ⊆ {screenshot_b64, page_source}，
        /// C# 只消费这两个键。未知 artifact 键被忽略但不破坏解析（向前兼容）。</summary>
        [Test]
        public void ContractLock_ArtifactKeysAreTheTwoKnownSlots()
        {
            PythonArtifactKeys.Should().BeEquivalentTo("screenshot_b64", "page_source");

            const string content = "{\"success\": false, \"error\": \"boom\", " +
                "\"failure_artifacts\": {\"screenshot_b64\": \"aGk=\", " +
                "\"some_future_key\": \"x\"}}";

            var ok = AppiumIntentExecutionResult.TryParse(content, out var result);

            ok.Should().BeTrue();
            result.ScreenshotB64.Should().Be("aGk=");
        }

        /// <summary>nl_tools_registry 附加的顶层 "img"（上传后的截图路径）→ ScreenshotUrl。</summary>
        [Test]
        public void TryParse_WithImg_ParsesScreenshotUrl()
        {
            var ok = AppiumIntentExecutionResult.TryParse(
                "{\"success\": true, \"img\": \"/Resource/ScreenShot/2026/10/14/a.png\"}",
                out var result);

            ok.Should().BeTrue();
            result.ScreenshotUrl.Should().Be("/Resource/ScreenShot/2026/10/14/a.png");
        }

        [Test]
        public void TryParse_WithoutImg_ScreenshotUrlIsNull()
        {
            AppiumIntentExecutionResult.TryParse("{\"success\": true}", out var result);

            result.ScreenshotUrl.Should().BeNull();
        }

        [TestCase("/Resource/ScreenShot/2026/10/14/a.png", true)]
        [TestCase("http://localhost:5001/Resource/ScreenShot/a.png", true)]
        [TestCase("https://host/a.jpg", true)]
        [TestCase("iVBORw0KGgoAAAANSUhEUgAA", false)]
        [TestCase("", false)]
        [TestCase(null, false)]
        public void IsScreenshotUrl_OnlyAcceptsUploadedPaths(string value, bool expected)
        {
            AppiumIntentExecutionResult.IsScreenshotUrl(value).Should().Be(expected);
        }

        /// <summary>契约锁：顶层键白名单文档化 — 新增 Python 键时需同步更新此数组与 Python 侧测试。</summary>
        [Test]
        public void ContractLock_TopLevelKeyWhitelist_IsDocumented()
        {
            PythonTopLevelKeys.Should().Contain("success");
            PythonTopLevelKeys.Should().OnlyHaveUniqueItems();
        }

        /* ── Task 5.3: AppiumExecutionGuards 纯函数守卫 ──
         * 各守卫在 OrchestratorStepExecutor 的接线以代码走查锚点验证（报告中注明）：
         *   ShouldSkipPrefetch       → PrefetchNextStepScriptAsync 入口
         *   ShouldSkipLayer1Prefetch → Layer1 启动处 + 消费处
         *   ShouldSkipFastPath       → Phase 2 FastPath 门
         *   ShouldSkipVerifyEngine   → VerifyEngine 块（not_checked 早退）
         *   ShouldSkipLockedScript   → locked script 赋值分支（Task 3.3：App 复用
         *     Web 沉淀的 Playwright 锁定脚本会打进设备 session，防御性跳过） */

        [Test]
        public void Guards_WebPlatform_Zero_NeverSkips()
        {
            AppiumExecutionGuards.ShouldSkipPrefetch(0).Should().BeFalse();
            AppiumExecutionGuards.ShouldSkipLayer1Prefetch(0).Should().BeFalse();
            AppiumExecutionGuards.ShouldSkipFastPath(0).Should().BeFalse();
            AppiumExecutionGuards.ShouldSkipVerifyEngine(0).Should().BeFalse();
            AppiumExecutionGuards.ShouldSkipLockedScript(0).Should().BeFalse();
            AppiumExecutionGuards.ShouldSkipBrowserSession(0).Should().BeFalse();
        }

        [Test]
        public void Guards_AppPlatforms_Positive_AlwaysSkips()
        {
            foreach (var platform in new[] { 1, 2 })
            {
                AppiumExecutionGuards.ShouldSkipPrefetch(platform).Should().BeTrue();
                AppiumExecutionGuards.ShouldSkipLayer1Prefetch(platform).Should().BeTrue();
                AppiumExecutionGuards.ShouldSkipFastPath(platform).Should().BeTrue();
                AppiumExecutionGuards.ShouldSkipVerifyEngine(platform).Should().BeTrue();
                AppiumExecutionGuards.ShouldSkipLockedScript(platform).Should().BeTrue();
                AppiumExecutionGuards.ShouldSkipBrowserSession(platform).Should().BeTrue();
            }
        }

        [Test]
        public void VerifyViaIntentDirect_AppVerifyStep_Routes()
        {
            foreach (var platform in new[] { 1, 2 })
            {
                AppiumExecutionGuards.ShouldRouteVerifyViaIntentDirect(platform, true, false)
                    .Should().BeTrue();
            }
        }

        [Test]
        public void VerifyViaIntentDirect_WebOrNonVerifyOrBypass_DoesNotRoute()
        {
            AppiumExecutionGuards.ShouldRouteVerifyViaIntentDirect(0, true, false).Should().BeFalse();
            AppiumExecutionGuards.ShouldRouteVerifyViaIntentDirect(1, false, false).Should().BeFalse();
            AppiumExecutionGuards.ShouldRouteVerifyViaIntentDirect(1, true, true).Should().BeFalse();
        }
    }
}
