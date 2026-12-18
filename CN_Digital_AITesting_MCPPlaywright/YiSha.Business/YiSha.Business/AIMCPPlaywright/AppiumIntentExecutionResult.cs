using System;
using Newtonsoft.Json.Linq;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// P-Appium-ResultContract (spec fix-appium-runtime-result-contract Task 2.1):
    /// STRUCTURED_INTENT_TOOL 在 platform > 0 时不生成脚本，而是直接执行动作并返回
    /// 结构化裁决（Python nl_tools_registry.py 平台分派 → appium_executor.execute_intent）：
    ///
    ///   {"success": bool, "element_id"?: str, "error"?: str,
    ///    "failure_artifacts"?: {"screenshot_b64"?: str, "page_source"?: str},
    ///    "img"?: str}   // 每步截图上传后的 /Resource/ScreenShot/... 路径
    /// MCP UI-first success requires verified=true and either legacy evidence/verified_by
    /// or verification_mode="llm_judged", verified_by="llm" and a nonempty reason.
    ///
    /// 契约锁：本类解析键集 ↔ Python appium_execute_intent 返回键集由双侧测试锁定
    /// （C#: YiSha.BusinessTest/AIMCPPlaywright/Orchestrator/AppiumIntentExecutionResultTests.cs；
    ///   Python: CMP tests/appium_server/test_appium_execute_intent_contract.py）。
    /// 键集漂移即测试失败。C# 侧对未知键宽容忽略（向前兼容）。
    /// </summary>
    public class AppiumIntentExecutionResult
    {
        public bool Success { get; set; }

        /// <summary>失败原因（success=false 时由 Python 返回；成功时缺省）。</summary>
        public string Error { get; set; }

        /// <summary>命中的元素 id（success=true 且定位到元素时返回；可能缺省）。</summary>
        public string ElementId { get; set; }

        /// <summary>失败现场截图（base64 ASCII）。failure_artifacts 缺失或截图失败时为 null。</summary>
        public string ScreenshotB64 { get; set; }

        /// <summary>失败现场 page_source（XML，前 5000 字符）。failure_artifacts 缺失或取源失败时为 null。</summary>
        public string PageSource { get; set; }

        /// <summary>步骤截图上传后的服务器路径（nl_tools_registry 顶层 "img"）。截图/上传失败时为 null。</summary>
        public string ScreenshotUrl { get; set; }

        /// <summary>Current UI evidence returned by the mobile observe-act-verify loop.</summary>
        public JObject Evidence { get; set; }
        public string VerifiedBy { get; set; }
        public string VerificationMode { get; set; }
        public string Reason { get; set; }
        public JArray ActionReceipts { get; set; }
        public int Performed { get; set; }
        /// <summary>Per-step outcomes from a single Copilot-owned full-case session.</summary>
        public JArray CaseStepResults { get; set; }

        /// <summary>ScreenShortUrl 只接受上传后的路径/URL；base64 等其它内容前端无法显示。</summary>
        public static bool IsScreenshotUrl(string value) =>
            !string.IsNullOrWhiteSpace(value)
            && (value.StartsWith("/", StringComparison.Ordinal)
                || value.StartsWith("http://", StringComparison.OrdinalIgnoreCase)
                || value.StartsWith("https://", StringComparison.OrdinalIgnoreCase));

        /// <summary>
        /// 将 STRUCTURED_INTENT_TOOL 的返回内容解析为 Appium 执行裁决。
        ///
        /// 畸形 JSON / 缺 success 键 → 返回 false（result = null，不抛异常）。
        /// 调用方必须把 false 视为终局失败而不是重试：platform&gt;0 时动作可能已在
        /// 设备上产生副作用，任何第二次执行型调用都会重复执行动作。
        /// failure_artifacts 是可选字段，缺失时 ScreenshotB64/PageSource 为 null（容错）。
        /// </summary>
        public static bool TryParse(string toolContent, out AppiumIntentExecutionResult result)
        {
            result = null;
            if (string.IsNullOrWhiteSpace(toolContent))
            {
                return false;
            }

            JObject json;
            try
            {
                json = JObject.Parse(toolContent);
            }
            catch (Newtonsoft.Json.JsonException)
            {
                /* 畸形 JSON / 非 JSON 内容 → 契约违约，安全判失败 */
                return false;
            }

            var successTok = json.GetValue("success");
            if (successTok == null || successTok.Type == JTokenType.Null)
            {
                /* 缺 success 键 → 契约违约，安全判失败 */
                return false;
            }

            bool success;
            if (successTok.Type == JTokenType.Boolean)
            {
                success = (bool)successTok;
            }
            else if (!bool.TryParse(successTok.ToString(), out success))
            {
                /* success 不是合法布尔 → 契约违约，安全判失败 */
                return false;
            }

            result = new AppiumIntentExecutionResult
            {
                Success = success,
                Error = json.GetValue("error")?.ToString(),
                ElementId = json.GetValue("element_id")?.ToString(),
                ScreenshotUrl = json.GetValue("img")?.ToString(),
                Evidence = json.GetValue("evidence") as JObject,
                VerifiedBy = json.GetValue("verified_by")?.ToString(),
                VerificationMode = json.GetValue("verification_mode")?.Type == JTokenType.String
                    ? json.Value<string>("verification_mode") : null,
                Reason = json.GetValue("reason")?.Type == JTokenType.String
                    ? json.Value<string>("reason") : null,
                ActionReceipts = json.GetValue("action_receipts") as JArray,
                CaseStepResults = json.GetValue("case_step_results") as JArray,
                Performed = int.TryParse(json.GetValue("performed")?.ToString(), out var performed)
                    ? performed : 0
            };

            bool hasCompletion = string.Equals(result.VerificationMode, "llm_judged",
                    StringComparison.Ordinal)
                ? string.Equals(result.VerifiedBy, "llm", StringComparison.Ordinal)
                    && !string.IsNullOrWhiteSpace(result.Reason)
                : result.Evidence != null && !string.IsNullOrWhiteSpace(result.VerifiedBy);

            if (success && string.Equals(json.GetValue("fallback")?.ToString(),
                    "mcp_ui_first", StringComparison.Ordinal)
                && (json.GetValue("verified")?.Type != JTokenType.Boolean
                    || json.GetValue("verified")?.Value<bool>() != true
                    || !hasCompletion))
            {
                result = null;
                return false;
            }

            /* failure_artifacts 缺失容错：两个产物字段保持 null */
            if (json.GetValue("failure_artifacts") is JObject artifacts)
            {
                result.ScreenshotB64 = artifacts.GetValue("screenshot_b64")?.ToString();
                result.PageSource = artifacts.GetValue("page_source")?.ToString();
            }

            return true;
        }
    }

    /// <summary>
    /// P-Appium 平台守卫（spec fix-appium-runtime-result-contract Task 3）—
    /// 抽为纯函数以便单测（AppiumIntentExecutionResultTests.Guards_*）；
    /// 各守卫在 OrchestratorStepExecutor 的接线锚点如下（web = 0 全部 false，行为字节不变）：
    ///   - ShouldSkipPrefetch        → PrefetchNextStepScriptAsync 入口（调用即执行，禁止预热）
    ///   - ShouldSkipLayer1Prefetch  → Layer1 启动处 + Layer1 结果消费处（防御双保险）
    ///   - ShouldSkipFastPath        → Phase 2 CapabilityLearned FastPath 门（App 无缓存脚本）
    ///   - ShouldSkipVerifyEngine    → VerifyEngine 块（universal_verify_executor 无 appium 分支）
    ///   - ShouldRouteVerifyViaIntentDirect → App verify 步骤改走 STRUCTURED_INTENT_TOOL
    ///     （appium_intent_adapter: verify → find_element 弱存在性检查）；无 hint 时才 not_checked
    ///   - ShouldSkipBrowserSession  → App 无 Playwright 浏览器会话：跳过 Phase2 登录、SessionGate、
    ///     HealSignal、set_step_meta、verify_page、inspect_control、失败 audit_dom
    ///     （close_browser 保留 — 它触发 CaseComplete 回调，会话缺失时安全）
    ///   - ShouldSkipLockedScript    → locked script 赋值分支（App 步骤无锁定脚本：锁定脚本
    ///     由 Web 执行沉淀，是 Playwright 代码；App 若复用会打进设备 session。跳过后
    ///     scriptBase64 保持空 → IntentDirect 路径接 Appium 裁决）
    /// </summary>
    internal static class AppiumExecutionGuards
    {
        internal static bool ShouldSkipPrefetch(int testPlatform) => testPlatform > 0;

        internal static bool ShouldSkipLayer1Prefetch(int testPlatform) => testPlatform > 0;

        internal static bool ShouldSkipFastPath(int testPlatform) => testPlatform > 0;

        internal static bool ShouldSkipVerifyEngine(int testPlatform) => testPlatform > 0;

        internal static bool ShouldRouteVerifyViaIntentDirect(
            int testPlatform, bool isVerifyStep, bool bypassVerifyEngine)
            => ShouldSkipVerifyEngine(testPlatform) && isVerifyStep && !bypassVerifyEngine;

        internal static bool ShouldSkipLockedScript(int testPlatform) => testPlatform > 0;

        internal static bool ShouldSkipBrowserSession(int testPlatform) => testPlatform > 0;
    }
}
