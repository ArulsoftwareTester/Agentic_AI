using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 路由缓存管理器 (public 代理，供 Controller 调用)
    /// </summary>
    public static class RouteCacheManager
    {
        public static void ClearCache() => OrchestratorToolRouter.ClearRouteCache();
        public static void MarkFailed(string stepDescription) => OrchestratorToolRouter.MarkRouteCacheFailed(stepDescription);

        /// <summary>
        /// P-Fix-UnlockCascadeCache: evict cache entries tagged with the given TestCaseId.
        /// Called when a case is unlocked (full unlock / cascade unlock / selective unlock)
        /// so the next run re-routes via LLM instead of reusing a stale cached decision.
        /// Returns the number of entries evicted.
        /// </summary>
        public static int ClearCacheByTestCase(long testCaseId)
            => OrchestratorToolRouter.ClearRouteCacheByTestCase(testCaseId);
    }

    /// <summary>
    /// 步骤动作 → MCP 工具路由器
    ///
    /// 路由策略: LLM Function Calling (与 Dify Agent 节点对齐)
    ///   - 工具定义从 MCP Server 动态获取 (tools/list)，增减工具无需重新编译
    ///   - LLM 理解步骤语义选择工具 + 提取参数，比正则更准确
    ///   - CouldMatchTool 仅做快速过滤 (wait/screenshot 等明显不匹配的步骤)
    ///
    /// 匹配失败的步骤自动降级到 LLM 生成脚本 (对应 Dify 的 AIGeneratePlaywright 子工作流)
    /// </summary>
    internal static class OrchestratorToolRouter
    {
        /* ── Tool Router 缓存 ──
         * 同一个 Action 描述的路由结果缓存，避免重复调 LLM Function Calling (~3-5s/次)。
         *
         * 与步骤锁(LockedStepScript)的区别:
         *   步骤锁: 用户手动验证过的确定性脚本，100% 可靠，永不过期
         *   路由缓存: LLM 自动判断的工具路由，可能出错，需要 TTL + 失败淘汰
         *
         * 缓存安全机制:
         *   1. TTL = 30分钟: 缓存自动过期，避免长期持有错误路由
         *   2. 失败淘汰: 如果缓存的路由结果导致执行失败，自动移除该缓存条目
         *   3. 步骤编辑感知: 缓存 key = stepDescription，步骤被编辑后 key 变化，自动 miss
         *   4. 容量控制: 最多 256 条，超出时清除最早的一半
         */
        private static readonly System.Collections.Concurrent.ConcurrentDictionary<string, CachedRouteEntry> _routeCache
            = new(System.StringComparer.OrdinalIgnoreCase);
        private const int CACHE_MAX_SIZE = 256;
        private static readonly TimeSpan CACHE_TTL = TimeSpan.FromMinutes(30);

        /* ── Per-Case Context (AsyncLocal) ──
         * P-Fix-UnlockCascadeCache: set by OrchestratorStepExecutor.ExecuteAllStepsAsync
         * at case entry, read by SetCache to tag entries with TestCaseId.
         * RouteCacheManager.ClearCacheByTestCase(testCaseId) uses this tag to evict
         * only this case's entries when the user unlocks the case.
         *
         * Why AsyncLocal (not method param): RouteViaLlmAsync has 4 production call
         * sites + 7 unit-test call sites. Changing the signature would touch all
         * of them. AsyncLocal flows through async call chains automatically and
         * requires zero changes at call sites. */
        private static readonly System.Threading.AsyncLocal<long?> _currentTestCaseId
            = new System.Threading.AsyncLocal<long?>();

        /// <summary>
        /// Set the current TestCaseId context (called by OrchestratorStepExecutor.ExecuteAllStepsAsync entry).
        /// All subsequent RouteViaLlmAsync/RouteViaLlmCoreAsync calls in this async flow
        /// will tag their cache entries with this TestCaseId.
        /// </summary>
        internal static void SetCurrentTestCaseContext(long testCaseId)
        {
            _currentTestCaseId.Value = testCaseId;
        }

        /// <summary>
        /// Clear the current TestCaseId context (called in finally block of ExecuteAllStepsAsync).
        /// </summary>
        internal static void ClearCurrentTestCaseContext()
        {
            _currentTestCaseId.Value = null;
        }

        /* ── Tool Name Alias Map ──
         * Maps old tool names (stored in locked scripts) to new consolidated tool names.
         * Populated incrementally as tools are renamed in P3-P6.
         *
         * Usage: ResolveToolName(rawName) before MCP tool invocation.
         * Locked scripts (RunStandard) reference old names → alias resolves to new name.
         * LLM routing (RunFromStart) returns new names directly → alias is no-op.
         */
        private static readonly Dictionary<string, string> ToolAliasMap = new(StringComparer.OrdinalIgnoreCase)
        {
            // P3: Scroll tools (4 → 1)
            { "drag_scroll_bar_to_bottom_async", "scroll_page" },
            { "drag_scroll_bar_to_top_async", "scroll_page" },
            { "drag_scroll_bar_to_right_async", "scroll_page" },
            { "drag_scroll_bar_to_left_async", "scroll_page" },
            // P4: Verify tools (7 → 4)
            { "verify_check_box_checked", "verify_element_state" },
            { "verify_field_exist", "verify_element_state" },
            { "verify_drop_down_box_correct", "verify_dropdown_options" },
            { "verify_selected_options_correct", "verify_dropdown_options" },
            { "verify_text_correct", "verify_value" },
            // verify_first_row_column_value_correct kept as alias for backward compat
            // P5: Table tools (5 → 4)
            { "table_navigation_click_by_label", "table_navigation" },
            { "table_navigation_select", "table_navigation" },
            // P6: Dropdown + Check tools (will be populated when P6 is executed)
        };

        /// <summary>
        /// Resolve a tool name through the alias map.
        /// If the name is an old tool name, returns the new name and logs the resolution.
        /// If the name is already a new name (or not in alias map), returns it unchanged.
        /// </summary>
        public static string ResolveToolName(string rawName)
        {
            if (string.IsNullOrEmpty(rawName))
                return rawName;

            if (ToolAliasMap.TryGetValue(rawName, out var newName))
            {
                LogHelper.Info($"[ToolRouter] Alias resolved: {rawName} → {newName}");
                return newName;
            }

            return rawName;
        }

        /// <summary>
        /// StructuredIntent 工具名常量
        /// </summary>
        public const string STRUCTURED_INTENT_TOOL = "structured_intent_executor";

        /// <summary>
        /// Universal VerifyEngine 工具名常量（只读验证步骤优先路径）
        /// </summary>
        public const string UNIVERSAL_VERIFY_TOOL = "universal_verify_executor";

        /// <summary>
        /// 判断步骤是否适合 StructuredIntent 解析（轻量正则预识别）
        ///
        /// 仅用于日志辅助：当 LLM 未选择 structured_intent_executor 但步骤明显是
        /// table/form 场景时，记录 WARN 日志帮助调试 prompt 效果。
        ///
        /// 不强制改写 LLM 路由结果（避免破坏 LLM 的判断）
        /// </summary>
        public static bool IsStructuredIntentCandidate(string stepDescription)
        {
            if (string.IsNullOrWhiteSpace(stepDescription))
                return false;

            var desc = stepDescription.ToLowerInvariant();
            // table 场景关键词
            if (desc.Contains("table") || desc.Contains("表格") ||
                desc.Contains("first row") || desc.Contains("第一行") ||
                desc.Contains("column") || desc.Contains("列"))
                return true;

            // form 场景关键词
            // P-Fix-CJKKeywords: 中英文双语 — 文本框/输入框/占位符/提示文字
            if (desc.Contains("textbox") || desc.Contains("input") ||
                desc.Contains("dropdown") || desc.Contains("下拉") ||
                desc.Contains("placeholder") || desc.Contains("占位") || desc.Contains("占位符") || desc.Contains("提示文字")
                || desc.Contains("文本框") || desc.Contains("输入框"))
                return true;

            return false;
        }

        /// <summary>
        /// 缓存条目（带过期时间和失败计数）
        /// </summary>
        private class CachedRouteEntry
        {
            public ToolRouteResult Result { get; set; }
            public DateTime CachedAt { get; set; } = DateTime.Now;
            public int FailCount { get; set; }

            /// <summary>
            /// P-Fix-UnlockCascadeCache: TestCaseId this entry was created under.
            /// null = created before per-case context was set (legacy/test path).
            /// Used by ClearRouteCacheByTestCase to evict only this case's entries on unlock.
            /// </summary>
            public long? TestCaseId { get; set; }

            public bool IsExpired => DateTime.Now - CachedAt > CACHE_TTL;

            /// <summary>连续失败 2 次则淘汰</summary>
            public bool ShouldEvict => FailCount >= 2;
        }

        /// <summary>
        /// 标记缓存条目为执行失败（供 StepExecutor 调用）
        /// 连续失败 2 次的条目会被自动淘汰
        /// </summary>
        public static void MarkRouteCacheFailed(string stepDescription)
        {
            if (string.IsNullOrWhiteSpace(stepDescription)) return;
            var cacheKey = stepDescription.Trim().ToLowerInvariant();
            if (_routeCache.TryGetValue(cacheKey, out var entry))
            {
                entry.FailCount++;
                if (entry.ShouldEvict)
                {
                    _routeCache.TryRemove(cacheKey, out _);
                    LogHelper.Warn(
                        $"[ToolRouter] Cache evicted due to repeated failures: {stepDescription.Substring(0, Math.Min(60, stepDescription.Length))}");
                }
            }
        }

        /// <summary>
        /// 清除所有缓存（用于步骤编辑后强制刷新）
        /// </summary>
        public static void ClearRouteCache()
        {
            _routeCache.Clear();
            LogHelper.Info("[ToolRouter] Cache cleared");
        }

        /// <summary>
        /// P-Fix-UnlockCascadeCache: evict only cache entries tagged with the given TestCaseId.
        /// Called by RouteCacheManager when a case is unlocked (BatchLockProcessor.UnlockAllAsync
        /// / StepLockProcessor.CascadeUnlockAsync / etc) so the next run will re-route via LLM
        /// instead of reusing a stale (possibly wrong) cached decision.
        ///
        /// Entries with TestCaseId=null (legacy/test path, prefetch without context) are kept
        /// to avoid penalizing other cases whose context was never set.
        ///
        /// Returns the number of entries evicted (for logging).
        /// </summary>
        public static int ClearRouteCacheByTestCase(long testCaseId)
        {
            if (testCaseId <= 0) return 0;

            var keysToRemove = _routeCache
                .Where(kvp => kvp.Value.TestCaseId.HasValue && kvp.Value.TestCaseId.Value == testCaseId)
                .Select(kvp => kvp.Key)
                .ToList();

            foreach (var key in keysToRemove)
                _routeCache.TryRemove(key, out _);

            LogHelper.Info(
                $"[ToolRouter] Cache cleared by TestCaseId={testCaseId}: evicted {keysToRemove.Count} entries, " +
                $"remaining={_routeCache.Count}");
            return keysToRemove.Count;
        }

        /// <summary>
        /// P-Fix-KeyboardRoute: 关键词预路由 — 明确的键盘按键模拟步骤直接路由到 structured_intent_executor(action=keyboard)。
        /// 避免被 LLM 误路由到 fill_input (因为 "Enter" 关键词歧义)。
        ///
        /// 匹配规则（大小写不敏感）：
        /// 1. 步骤描述含 "keyboard" / "键盘" / "press key" / "按下" 关键词
        /// 2. 从步骤描述提取按键名（直接透传原始文本到 intent.value，归一化由 executor 端 _normalize_keyboard_key 完成）
        ///
        /// 返回 null 表示不是键盘按键步骤，走正常 LLM 路由。
        /// </summary>
        private static ToolRouteResult TryRouteKeyboardInput(string stepDescription)
        {
            if (string.IsNullOrWhiteSpace(stepDescription))
                return null;

            var desc = stepDescription.Trim();

            // 关键词触发条件：步骤描述明确表示"模拟键盘按键"
            // 注意：单独的 "enter" 不触发（避免 "Enter 'John' in name field" 误判）
            var triggerPatterns = new[]
            {
                @"simulate\s+keyboard", @"keyboard\s+input", @"press\s+key",
                @"按下键盘", @"模拟键盘", @"键盘输入", @"按下.*键"
            };

            bool isKeyboardStep = false;
            foreach (var pattern in triggerPatterns)
            {
                if (Regex.IsMatch(desc, pattern, RegexOptions.IgnoreCase))
                {
                    isKeyboardStep = true;
                    break;
                }
            }

            if (!isKeyboardStep)
                return null;

            // 从步骤描述提取按键名 — 不做归一化，直接透传到 intent.value
            // executor 端 _normalize_keyboard_key 会处理 enter→Enter / 回车→Enter / tab→Tab 等所有变体
            string keyValue = ExtractKeyValueFromStep(desc);
            if (string.IsNullOrEmpty(keyValue))
                return null;

            // 构造 structured_intent_executor intent JSON
            // 模板：{"action":"keyboard","value":"<key>","target":{"type":"input"}}
            // form_executor 中 _key 取自 _target.get("key") || _intent.get("key") || _value（action=keyboard 时）
            var intentJson = $"{{\"action\":\"keyboard\",\"value\":\"{keyValue}\",\"target\":{{\"type\":\"input\"}}}}";

            return new ToolRouteResult
            {
                ToolName = "structured_intent_executor",
                Arguments = new Dictionary<string, object> { { "intent", intentJson } },
                RuleName = "KeyboardKeywordPreRoute"
            };
        }

        /// <summary>
        /// P-Fix-RangePickerRoute: RangePicker continuous selection steps bypass LLM guess.
        /// Prevents LLM from splitting range values on '~' and range labels on ','.
        ///
        /// Trigger: step description contains '~' (range separator) AND a date picker keyword.
        /// Example: "Select date '2026-07-06 16:02:58~2026-07-17 16:03:07' from 'Start Date,End Date' date picker"
        /// → intent with value="2026-07-06 16:02:58~2026-07-17 16:03:07" (full range, NOT split)
        ///   and label="Start Date,End Date" (full label, NOT split)
        ///
        /// Without this pre-route, LLM splits the range value into a single date
        /// (e.g., value="2026-07-06 16:02:58", label="Start Date"), causing only Start
        /// to be selected → OK button never enables → step fails.
        /// </summary>

        /// <summary>
        /// P-Fix-TabClickRoute: Pre-route tab/sub-tab click steps to structured_intent_executor.
        /// Prevents LLM from generating scripts with div[role='tablist'] that cause
        /// strict mode violation when multiple tablist elements exist.
        /// </summary>
        private static ToolRouteResult TryRouteTabClick(string stepDescription)
        {
            if (string.IsNullOrWhiteSpace(stepDescription))
                return null;

            var desc = stepDescription.Trim();

            // Must contain tab keyword to qualify
            // P-Fix-CJKKeywords: 中英文双语 — 标签页/子标签/选项卡
            bool hasTabKeyword = desc.IndexOf("tab", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("sub-tab", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("subtab", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("标签页", StringComparison.Ordinal) >= 0
                || desc.IndexOf("子标签", StringComparison.Ordinal) >= 0
                || desc.IndexOf("选项卡", StringComparison.Ordinal) >= 0;
            if (!hasTabKeyword)
                return null;

            // Must NOT be a verification step
            if (StepActionSemantics.IsVerificationAssertion(desc))
                return null;

            // Must be a click action (not select/fill)
            // P-Fix-CJKKeywords: 中英文双语 — 点击/导航/跳转/激活/切换
            bool isClickAction = desc.StartsWith("Click", StringComparison.OrdinalIgnoreCase)
                || desc.IndexOf("click", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("navigate", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("activate", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("点击", StringComparison.Ordinal) >= 0
                || desc.IndexOf("导航", StringComparison.Ordinal) >= 0
                || desc.IndexOf("跳转", StringComparison.Ordinal) >= 0
                || desc.IndexOf("激活", StringComparison.Ordinal) >= 0
                || desc.IndexOf("切换", StringComparison.Ordinal) >= 0;
            if (!isClickAction)
                return null;

            // Extract tab text from quoted text
            string tabText = null;
            var match = Regex.Match(desc, @"['""]([^'""]+)['""]\s*(?:tab|sub-tab|subtab)",
                RegexOptions.IgnoreCase);
            if (match.Success)
                tabText = match.Groups[1].Value;
            else
            {
                // Try "tab labeled 'XXX'" or "tab 'XXX'"
                match = Regex.Match(desc, @"tab(?:\s+labeled)?\s+['""]([^'""]+)['""]",
                    RegexOptions.IgnoreCase);
                if (match.Success)
                    tabText = match.Groups[1].Value;
                else
                {
                    // Try "labeled 'XXX'" pattern
                    match = Regex.Match(desc, @"labeled\s+['""]([^'""]+)['""]",
                        RegexOptions.IgnoreCase);
                    if (match.Success)
                        tabText = match.Groups[1].Value;
                }
            }

            if (string.IsNullOrWhiteSpace(tabText))
                return null;

            var intent = new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["type"] = "tab",
                    ["value"] = tabText
                },
                ["semantic_locator"] = new JObject
                {
                    ["context"] = "page",
                    ["label"] = tabText
                }
            };

            return new ToolRouteResult
            {
                ToolName = "structured_intent_executor",
                Arguments = new Dictionary<string, object>
                {
                    { "intent", intent.ToString(Formatting.None) }
                },
                RuleName = "tab-click-pre-route"
            };
        }

        private static ToolRouteResult TryRouteRangePicker(string stepDescription)
        {
            if (string.IsNullOrWhiteSpace(stepDescription))
                return null;

            var desc = stepDescription.Trim();

            // Trigger: must contain '~' (range separator) and a date picker keyword
            if (!desc.Contains("~"))
                return null;

            bool isDatePickerStep = desc.IndexOf("date picker", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("datepicker", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("range picker", StringComparison.OrdinalIgnoreCase) >= 0
                // P-Fix-CJKKeywords: 中英文双语 — 日期选择器/日期范围选择器/时间选择器
                || desc.IndexOf("日期选择器", StringComparison.Ordinal) >= 0
                || desc.IndexOf("日期范围", StringComparison.Ordinal) >= 0
                || desc.IndexOf("时间选择器", StringComparison.Ordinal) >= 0
                || desc.IndexOf("日期选择", StringComparison.Ordinal) >= 0;
            if (!isDatePickerStep)
                return null;

            // Extract value and label from patterns like:
            //   "Select date '<value>' from '<label>' date picker"
            //   "Select '<value>' from '<label>' date picker"
            //   "Select date '<value>' from '<label>' picker"
            // Value is captured non-greedily up to the next single quote.
            var match = Regex.Match(desc,
                @"Select\s+date\s+'([^']+)'\s+from\s+'([^']+)'\s+(?:date\s+)?picker",
                RegexOptions.IgnoreCase);
            if (!match.Success)
            {
                // Fallback pattern: "Select '<value>' from '<label>' date picker"
                match = Regex.Match(desc,
                    @"Select\s+'([^']+~[^']+)'\s+from\s+'([^']+)'\s+(?:date\s+)?picker",
                    RegexOptions.IgnoreCase);
            }
            if (!match.Success)
                return null;

            var rangeValue = match.Groups[1].Value;
            var rangeLabel = match.Groups[2].Value;

            // Sanity: value must contain '~' (range separator)
            if (!rangeValue.Contains("~"))
                return null;

            // Construct structured_intent_executor intent JSON.
            // The full range value and label are preserved as-is so that
            // form_executor's _fill_ant_range_picker_continuous handles both
            // start and end in one dropdown session.
            var intent = new JObject
            {
                ["action"] = "select",
                ["target"] = new JObject
                {
                    ["type"] = "input",
                    ["semantic_locator"] = new JObject
                    {
                        ["context"] = "form",
                        ["label"] = rangeLabel
                    }
                },
                ["value"] = rangeValue
            };

            return new ToolRouteResult
            {
                ToolName = STRUCTURED_INTENT_TOOL,
                Arguments = new Dictionary<string, object>
                {
                    { "intent", intent.ToString(Formatting.None) }
                },
                RuleName = "RangePickerPreRoute"
            };
        }

        /// <summary>
        /// P-Fix-DropdownSelectRoute: Dropdown selection steps bypass LLM guess.
        /// Prevents LLM from routing dropdown selection to AIGeneratePlaywright (standalone scripts)
        /// which have broken element location logic and produce errors like
        /// "X dropdown trigger not found or not visible".
        ///
        /// Trigger: step description contains "dropdown" keyword AND a select/choose action verb.
        /// Example: "Select 'test' from 'Service' dropdown list"
        /// → intent with action=select, label="Service", value="test"
        /// </summary>
        private static ToolRouteResult TryRouteDropdownSelect(string stepDescription)
        {
            if (string.IsNullOrWhiteSpace(stepDescription))
                return null;

            var desc = stepDescription.Trim();

            // Must contain a dropdown keyword to qualify
            bool hasDropdownKeyword = desc.IndexOf("dropdown", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("drop-down", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("下拉", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("combobox", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("combo box", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("select list", StringComparison.OrdinalIgnoreCase) >= 0;
            if (!hasDropdownKeyword)
                return null;

            // Must NOT be a date picker step (handled by TryRouteRangePicker)
            // P-Fix-CJKKeywords: 中英文双语 — 日期选择器/日期范围/时间选择器
            if (desc.IndexOf("date picker", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("datepicker", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("range picker", StringComparison.OrdinalIgnoreCase) >= 0
                || desc.IndexOf("日期选择器", StringComparison.Ordinal) >= 0
                || desc.IndexOf("日期范围", StringComparison.Ordinal) >= 0
                || desc.IndexOf("时间选择器", StringComparison.Ordinal) >= 0
                || desc.IndexOf("日期选择", StringComparison.Ordinal) >= 0)
                return null;

            // Must NOT be a verification step
            if (StepActionSemantics.IsVerificationAssertion(desc))
                return null;

            // Must NOT be a checkbox/radio step (handled by TryRouteFormOptionOperation)
            if (Regex.IsMatch(desc, @"\b(checkbox|radio\s+button|复选框|单选框|单选按钮)\b",
                RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                return null;

            // Extract value and label from common patterns
            string value = null;
            string label = null;

            // Pattern 1: Select/Choose 'value' from (the) 'label' dropdown
            var match = Regex.Match(desc,
                @"(?:Select|Choose|Pick)\s+['""]([^'""]+)['""]\s+from\s+(?:the\s+)?['""]([^'""]+)['""]\s+(?:dropdown|drop-down|combo\s*box|select\s+list|下拉)",
                RegexOptions.IgnoreCase);
            if (match.Success)
            {
                value = match.Groups[1].Value;
                label = match.Groups[2].Value;
            }

            // Pattern 2: Select 'value' in 'label' dropdown
            if (value == null)
            {
                match = Regex.Match(desc,
                    @"(?:Select|Choose|Pick)\s+['""]([^'""]+)['""]\s+in\s+(?:the\s+)?['""]([^'""]+)['""]\s+(?:dropdown|drop-down|combo\s*box|select\s+list|下拉)",
                    RegexOptions.IgnoreCase);
                if (match.Success)
                {
                    value = match.Groups[1].Value;
                    label = match.Groups[2].Value;
                }
            }

            // Pattern 3: Select 'value' from dropdown 'label'
            if (value == null)
            {
                match = Regex.Match(desc,
                    @"(?:Select|Choose|Pick)\s+['""]([^'""]+)['""]\s+from\s+(?:dropdown|drop-down|combo\s*box|下拉)\s+['""]([^'""]+)['""]",
                    RegexOptions.IgnoreCase);
                if (match.Success)
                {
                    value = match.Groups[1].Value;
                    label = match.Groups[2].Value;
                }
            }

            // Pattern 4: Chinese — 在 'X' 下拉框中选择 'Y'
            if (value == null)
            {
                match = Regex.Match(desc,
                    @"在\s*['""]([^'""]+)['""]\s*(?:下拉框|下拉列表)\s*中(?:选择|选中)\s*['""]([^'""]+)['""]",
                    RegexOptions.IgnoreCase);
                if (match.Success)
                {
                    label = match.Groups[1].Value;
                    value = match.Groups[2].Value;
                }
            }

            if (string.IsNullOrEmpty(value) || string.IsNullOrEmpty(label))
                return null;

            // Construct structured_intent_executor intent JSON
            var intent = new JObject
            {
                ["action"] = "select",
                ["target"] = new JObject
                {
                    ["type"] = "input",
                    ["semantic_locator"] = new JObject
                    {
                        ["context"] = "form",
                        ["label"] = label
                    }
                },
                ["value"] = value
            };

            return new ToolRouteResult
            {
                ToolName = STRUCTURED_INTENT_TOOL,
                Arguments = new Dictionary<string, object>
                {
                    { "intent", intent.ToString(Formatting.None) }
                },
                RuleName = "DropdownSelectPreRoute"
            };
        }

        /// <summary>
        /// P-Fix-FormOptionRoute: checkbox/radio option selection steps bypass VerifyEngine and LLM guess.
        /// e.g. "Check the 'External Resource' checkbox under Resource Request"
        /// </summary>
        private static ToolRouteResult TryRouteFormOptionOperation(string stepDescription, string intentHintJson = null)
        {
            if (!StepActionSemantics.IsFormControlSelection(stepDescription))
                return null;

            var hint = !string.IsNullOrWhiteSpace(intentHintJson)
                ? IntentHintParser.Parse(intentHintJson)
                : null;
            hint = StepActionSemantics.ApplyOperationCorrections(stepDescription, hint);

            var sem = new JObject { ["context"] = hint.Context ?? "form" };
            if (!string.IsNullOrEmpty(hint.Label))
                sem["label"] = hint.Label;

            var target = new JObject
            {
                ["type"] = hint.TargetType ?? "checkbox",
                ["semantic_locator"] = sem
            };

            var intent = new JObject
            {
                ["action"] = hint.Action ?? "select",
                ["target"] = target
            };
            if (!string.IsNullOrEmpty(hint.Value))
                intent["value"] = hint.Value;

            return new ToolRouteResult
            {
                ToolName = STRUCTURED_INTENT_TOOL,
                Arguments = new Dictionary<string, object>
                {
                    { "intent", intent.ToString(Formatting.None) }
                },
                RuleName = "FormOptionOperationPreRoute"
            };
        }

        /// <summary>
        /// 从步骤描述中提取按键名（不归一化，由 executor 端处理）。
        /// 优先级：
        ///   1. 引号包裹的按键名，如 'Enter' / "Enter" / `Enter`
        ///   2. "press/按下" 后面的单词
        ///   3. 中文按键名（回车/制表符/空格 等）
        /// </summary>
        private static string ExtractKeyValueFromStep(string desc)
        {
            // 1. 引号包裹的按键名
            var quotedKeyMatch = Regex.Match(desc, @"['""`]([A-Za-z]+)['""`]");
            if (quotedKeyMatch.Success)
                return quotedKeyMatch.Groups[1].Value;

            // 2. "press/按下/hit" 后面的单词（英文）
            var pressKeyMatch = Regex.Match(desc, @"(?:press|hit|按下)\s+([A-Za-z]+)", RegexOptions.IgnoreCase);
            if (pressKeyMatch.Success)
                return pressKeyMatch.Groups[1].Value;

            // 3. 中文按键名直接透传（executor 端 _normalize_keyboard_key 会归一化）
            var chineseKeys = new[] { "回车", "制表符", "空格", "退出", "退格", "删除",
                                     "上方向键", "下方向键", "左方向键", "右方向键" };
            foreach (var key in chineseKeys)
            {
                if (desc.IndexOf(key, StringComparison.OrdinalIgnoreCase) >= 0)
                    return key;
            }

            return null;
        }

        /// <summary>
        /// 判断步骤是否可能匹配 MCP 工具 (用于快速过滤)
        ///
        /// 某些步骤类型几乎不可能匹配 (如 "等待页面加载"、"截图" 等)，
        /// 可以直接跳过路由，节省 LLM 调用开销
        /// </summary>
        public static bool CouldMatchTool(string stepDescription)
        {
            if (string.IsNullOrWhiteSpace(stepDescription))
                return false;

            var skipPatterns = new[]
            {
                @"^wait\s", @"^等待", @"^sleep", @"^delay",
                @"^screenshot", @"^截图", @"^refresh", @"^刷新",
                // P-Fix-CJKKeywords: 中英文双语 — 睡眠/延迟/暂停
                @"^睡眠", @"^延迟", @"^暂停"
            };

            var desc = stepDescription.Trim().ToLowerInvariant();
            foreach (var pattern in skipPatterns)
            {
                if (Regex.IsMatch(desc, pattern, RegexOptions.IgnoreCase))
                    return false;
            }

            return true;
        }

        /// <summary>
        /// LLM Agent 路由 - 调 OpenAI Function Calling 选择 MCP 工具
        ///
        /// 对应 Dify 工作流中 Agent 节点的工具选择逻辑:
        ///   Agent (gpt-4.1) 分析步骤描述 → 从 oneforma_mcp 工具中选择 → 提取参数
        ///
        /// 工具定义从 MCP Server 动态获取 (tools/list)，增减工具无需重新编译
        /// </summary>
        /// <param name="stepDescription">标准化步骤描述</param>
        /// <param name="openAiService">OpenAI 服务实例</param>
        /// <param name="mcpService">MCP 服务实例 (用于动态获取工具定义)</param>
        /// <param name="cancellationToken">取消令牌</param>
        /// <returns>路由结果，null 表示 LLM 也无法匹配 (需要降级到 LLM 生成脚本)</returns>
        public static async Task<ToolRouteResult> RouteViaLlmAsync(
            string stepDescription,
            OrchestratorOpenAiService openAiService,
            OrchestratorMcpService mcpService,
            CancellationToken cancellationToken = default,
            string previousStepsContext = null,
            string intentHint = null,
            string semanticMemoryJson = null)
        {
            /* Wrapper：从 mcpService 获取工具定义，调 Core（纯 LLM 路由）
             * 保留原签名以向后兼容现有调用点（OrchestratorStepExecutor / HealRouter 等）。
             * PrefetchLayer1Router 不走此 wrapper，直接调 RouteViaLlmCoreAsync，
             * 通过 IToolDefinitionProvider 窄接口获取工具定义，
             * 物理上隔离对 OrchestratorMcpService 执行类方法的访问。
             * 详见 specs/MCPPlaywright-Prefetch-Layer1-Advance-Spec.md §3.2 层级 1 */

            var mcpTools = mcpService != null
                ? await mcpService.GetOneFormaToolDefinitionsAsync()
                : null;

            return await RouteViaLlmCoreAsync(
                stepDescription, openAiService, mcpTools, cancellationToken,
                previousStepsContext, intentHint, semanticMemoryJson);
        }

        /// <summary>
        /// LLM Tool Router 核心路由逻辑（纯 LLM 调用，不依赖 OrchestratorMcpService）
        ///
        /// 与 RouteViaLlmAsync 的区别：
        ///   - 不接收 mcpService 参数，tools 由外部提供
        ///   - 函数内部仅调用 LLM，不调任何 MCP 方法
        ///   - 用于 PrefetchLayer1Router，通过 IToolDefinitionProvider 窄接口隔离
        ///
        /// 详见 specs/MCPPlaywright-Prefetch-Layer1-Advance-Spec.md §3.2 层级 1
        /// </summary>
        /// <param name="stepDescription">标准化步骤描述</param>
        /// <param name="openAiService">OpenAI 服务实例</param>
        /// <param name="mcpTools">MCP 工具定义列表（由调用方通过 IToolDefinitionProvider.GetToolDefinitionsAsync 获取）</param>
        /// <param name="cancellationToken">取消令牌</param>
        /// <returns>路由结果，null 表示 LLM 也无法匹配</returns>
        public static async Task<ToolRouteResult> RouteViaLlmCoreAsync(
            string stepDescription,
            OrchestratorOpenAiService openAiService,
            JArray mcpTools,
            CancellationToken cancellationToken = default,
            string previousStepsContext = null,
            string intentHint = null,
            string semanticMemoryJson = null)
        {
            if (string.IsNullOrWhiteSpace(stepDescription) || openAiService == null)
                return null;

            /* ── 缓存命中：同一个 Action 描述直接返回，省 ~3-5s LLM 调用 ──
             * P0-A: 缓存 key 加入 contextHash（previousStepsContext + intentHint），
             * 同一 step 在不同 context 下路由不同，避免缓存误命中。 */
            var contextHash = ComputeContextHash(previousStepsContext, intentHint);
            var cacheKey = BuildCacheKey(stepDescription, contextHash);

            /* P0-A-Verify: 日志确认 intent_hint + contextHash 真的 fire */
            var stepPreview = stepDescription.Length > 60 ? stepDescription.Substring(0, 60) : stepDescription;
            LogHelper.Info(
                $"[ToolRouter-P0A-Verify] step=\"{stepPreview}\" | intentHint={(string.IsNullOrEmpty(intentHint) ? "NULL" : "PRESENT")} | contextHash={(string.IsNullOrEmpty(contextHash) ? "EMPTY" : contextHash)} | caseContext={(string.IsNullOrEmpty(previousStepsContext) ? "NULL" : "PRESENT")}");

            /* P-Fix-FormOptionRoute: checkbox/radio 勾选操作预路由 — 避免 Check 误判 verify/dropdown */
            var formOptionRoute = TryRouteFormOptionOperation(stepDescription, intentHint);
            if (formOptionRoute != null)
            {
                LogHelper.Info(
                    $"[ToolRouter] Form option pre-route hit: {stepDescription.Substring(0, Math.Min(60, stepDescription.Length))} → structured_intent_executor(action=select, checkbox)");
                return formOptionRoute;
            }

            /* P-Fix-KeyboardRoute: 关键词预路由 — 明确的键盘按键模拟步骤直接路由到 structured_intent_executor(action=keyboard)。
             * 原因：LLM 路由会把 "Simulate keyboard input 'Enter'" 误解为 fill value="Enter"。
             * keyboard_input_async 工具已被删除（commit 3361be4），统一走 structured_intent_executor(action=keyboard)，
             * 由 form_executor 的 _FORM_ACTION_KEYBOARD 块处理，按键名归一化由 _normalize_keyboard_key 完成。
             * 判断依据：步骤描述明确含 keyboard/press key/按下键盘 等关键词（按键名无需穷举，直接透传到 intent.value）。 */
            var keyboardRoute = TryRouteKeyboardInput(stepDescription);
            if (keyboardRoute != null)
            {
                var keyValue = keyboardRoute.Arguments != null && keyboardRoute.Arguments.TryGetValue("value", out var v) ? v?.ToString() : "";
                LogHelper.Info(
                    $"[ToolRouter] Keyboard keyword pre-route hit: {stepDescription.Substring(0, Math.Min(60, stepDescription.Length))} → structured_intent_executor(action=keyboard, value={keyValue})");
                return keyboardRoute;
            }

            /* P-Fix-RangePickerRoute: RangePicker continuous selection steps bypass LLM guess.
             * Prevents LLM from splitting range values on '~' and range labels on ','.
             * Example: "Select date '2026-07-06 16:02:58~2026-07-17 16:03:07' from 'Start Date,End Date' date picker"
             * → intent with full range value and full label (NOT split).
             * Without this, LLM extracts only the first date and first label part,
             * causing only Start to be selected → OK button never enables. */
            var rangePickerRoute = TryRouteRangePicker(stepDescription);
            if (rangePickerRoute != null)
            {
                LogHelper.Info(
                    $"[ToolRouter] RangePicker pre-route hit: {stepDescription.Substring(0, Math.Min(60, stepDescription.Length))} → structured_intent_executor(action=select, range picker)");
                return rangePickerRoute;
            }

            /* P-Fix-DropdownSelectRoute: Dropdown selection steps bypass LLM guess.
             * Prevents LLM from routing dropdown selection to AIGeneratePlaywright (standalone scripts)
             * which have broken element location logic and fail with "X dropdown trigger not found".
             * Routes directly to structured_intent_executor(action=select) → form executor's _locate_combobox. */
            var dropdownSelectRoute = TryRouteDropdownSelect(stepDescription);
            if (dropdownSelectRoute != null)
            {
                LogHelper.Info(
                    $"[ToolRouter] Dropdown select pre-route hit: {stepDescription.Substring(0, Math.Min(60, stepDescription.Length))} → structured_intent_executor(action=select, dropdown)");
                return dropdownSelectRoute;
            }

            /* P-Fix-TabClickRoute: Tab/sub-tab click steps bypass LLM guess.
             * Prevents LLM from generating scripts with div[role='tablist'] that cause
             * strict mode violation when multiple tablist elements exist on the page.
             * Routes to structured_intent_executor(action=click) → form executor's _locate_tab. */
            var tabClickRoute = TryRouteTabClick(stepDescription);
            if (tabClickRoute != null)
            {
                LogHelper.Info(
                    $"[ToolRouter] Tab click pre-route hit: {stepDescription.Substring(0, Math.Min(60, stepDescription.Length))} → structured_intent_executor(action=click, tab)");
                return tabClickRoute;
            }

            if (_routeCache.TryGetValue(cacheKey, out var cachedEntry))
            {
                if (cachedEntry.IsExpired)
                {
                    _routeCache.TryRemove(cacheKey, out _);
                    LogHelper.Info(
                        $"[ToolRouter] Cache expired for: {stepDescription.Substring(0, Math.Min(60, stepDescription.Length))}");
                }
                else
                {
                    LogHelper.Info(
                        $"[ToolRouter] Cache hit for: {stepDescription.Substring(0, Math.Min(60, stepDescription.Length))} → {cachedEntry.Result.ToolName}");
                    return cachedEntry.Result;
                }
            }

            var startTime = DateTime.Now;

            try
            {
                /* tools 由外部提供（Core 版本不再自己获取 mcpTools） */
                var tools = ConvertMcpToolsToFunctionCalling(mcpTools);

                var systemPrompt = OrchestratorPromptProvider.McpToolRouterAgentSystem;

                /* P0-A: userPrompt 优先注入 intent_hint（结构化意图），
                 * 其次注入 previousStepsContext（结构化 case context JSON）。
                 * LMSL: 注入 semanticMemoryJson（上次失败时的 DOM 语义记忆）。
                 * intent_hint 是标准化阶段产出的强信号，Router 应优先遵循。 */
                var userPrompt = BuildUserPrompt(stepDescription, previousStepsContext, intentHint, semanticMemoryJson);

                var messages = new object[]
                {
                    new { role = "system", content = systemPrompt },
                    new { role = "user", content = userPrompt }
                };

                /* 使用 OpenAI Function Calling */
                // gpt-5.2 is a reasoning model: requires max_completion_tokens (not max_tokens)
                var requestBody = new
                {
                    messages,
                    temperature = 0.1,
                    max_completion_tokens = 512,
                    model = OrchestratorConstants.DEFAULT_LLM_MODEL,
                    tools,
                    tool_choice = "auto"
                };

                var response = await openAiService.ChatCompletionRawAsync(
                    requestBody, cancellationToken);

                /* 解析 Function Calling 响应 */
                var toolCalls = response?["choices"]?[0]?["message"]?["tool_calls"];
                if (toolCalls == null || !toolCalls.HasValues)
                {
                    LogHelper.Info(
                        $"[ToolRouter] LLM Agent 未选择工具: {stepDescription.Substring(0, Math.Min(60, stepDescription.Length))}");
                    return null;
                }

                var firstCall = toolCalls.First;
                var functionName = firstCall?["function"]?["name"]?.ToString();
                var functionArgs = firstCall?["function"]?["arguments"]?.ToString();

                if (string.IsNullOrEmpty(functionName))
                    return null;

                /* 解析参数 */
                var arguments = new Dictionary<string, object>();
                if (!string.IsNullOrEmpty(functionArgs))
                {
                    try
                    {
                        var parsedArgs = JsonConvert.DeserializeObject<Dictionary<string, object>>(functionArgs);
                        if (parsedArgs != null)
                            arguments = parsedArgs;
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Warn($"[ToolRouter] LLM parameter parsing failed: {ex.Message}");
                    }
                }

                var durationMs = (DateTime.Now - startTime).TotalMilliseconds;
                /* Resolve tool name through alias map (old → new) */
                functionName = ResolveToolName(functionName);
                LogHelper.Info(
                    $"[ToolRouter] LLM Agent 路由成功: tool={functionName}, " +
                    $"params={arguments.Count}, duration={durationMs:F0}ms");

                /* StructuredIntent 候选日志：LLM 未选 structured_intent_executor 但步骤是候选 */
                if (functionName != STRUCTURED_INTENT_TOOL &&
                    IsStructuredIntentCandidate(stepDescription))
                {
                    LogHelper.Warn(
                        $"[ToolRouter] Step is StructuredIntent candidate but LLM chose {functionName}: " +
                        $"{stepDescription.Substring(0, Math.Min(80, stepDescription.Length))}");
                }

                var routeResult = new ToolRouteResult
                {
                    ToolName = functionName,
                    Arguments = arguments,
                    RuleName = $"llm_agent:{functionName}"
                };

                /* ── 缓存写入：后续相同 Action 直接命中，省 ~3-5s ── */
                if (_routeCache.Count >= CACHE_MAX_SIZE)
                {
                    /* 简单容量控制：清除过期条目，如仍超限则清除最早的一半 */
                    var expiredKeys = _routeCache.Where(kvp => kvp.Value.IsExpired || kvp.Value.ShouldEvict)
                        .Select(kvp => kvp.Key).ToList();
                    foreach (var key in expiredKeys)
                        _routeCache.TryRemove(key, out _);

                    if (_routeCache.Count >= CACHE_MAX_SIZE)
                    {
                        var keysToRemove = _routeCache.OrderBy(kvp => kvp.Value.CachedAt)
                            .Take(CACHE_MAX_SIZE / 2).Select(kvp => kvp.Key).ToList();
                        foreach (var key in keysToRemove)
                            _routeCache.TryRemove(key, out _);
                    }
                }
                _routeCache.TryAdd(cacheKey, new CachedRouteEntry
                {
                    Result = routeResult,
                    /* P-Fix-UnlockCascadeCache: tag entry with current TestCaseId (from AsyncLocal
                     * set by OrchestratorStepExecutor.ExecuteAllStepsAsync). Null when no context
                     * is set (legacy / unit tests / prefetch-before-context). */
                    TestCaseId = _currentTestCaseId.Value
                });

                return routeResult;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[ToolRouter] LLM Agent route exception: {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// 将 MCP tools/list 返回的工具定义转换为 OpenAI Function Calling 格式
        ///
        /// MCP 格式: { name, description, inputSchema: { type: "object", properties: {...}, required: [...] } }
        /// OpenAI 格式: { type: "function", function: { name, description, parameters: {...} } }
        ///
        /// 如果 MCP 工具列表获取失败，回退到空数组 (LLM 将无法选择工具，降级到脚本生成)
        /// </summary>
        private static object[] ConvertMcpToolsToFunctionCalling(JArray mcpTools)
        {
            if (mcpTools == null || mcpTools.Count == 0)
            {
                LogHelper.Warn("[ToolRouter] No MCP tools available, LLM routing will have no tools to choose from");
                return Array.Empty<object>();
            }

            var result = new List<object>(mcpTools.Count);

            foreach (var tool in mcpTools)
            {
                var name = tool["name"]?.ToString();
                var description = tool["description"]?.ToString() ?? "";

                if (string.IsNullOrEmpty(name))
                    continue;

                /* MCP inputSchema 直接兼容 OpenAI parameters 格式 (都是 JSON Schema) */
                var parameters = tool["inputSchema"] ?? new JObject
                {
                    ["type"] = "object",
                    ["properties"] = new JObject()
                };

                result.Add(new
                {
                    type = "function",
                    function = new
                    {
                        name,
                        description,
                        parameters
                    }
                });
            }

            LogHelper.Info($"[ToolRouter] Converted {result.Count} MCP tools to Function Calling format");
            return result.ToArray();
        }

        /// <summary>
        /// P0-A: 构建 LLM Router 的 user prompt。
        /// 优先注入 intent_hint（标准化阶段产出的强信号），其次注入 case context（结构化 JSON）。
        /// LMSL: 注入 semantic_memory（上次失败时的 DOM 语义记忆），让 LLM 看到页面结构。
        /// </summary>
        private static string BuildUserPrompt(string stepDescription, string caseContextJson, string intentHintJson, string semanticMemoryJson)
        {
            var sb = new System.Text.StringBuilder();
            bool hasHint = !string.IsNullOrWhiteSpace(intentHintJson);
            bool hasCtx = !string.IsNullOrWhiteSpace(caseContextJson);
            bool hasMemory = !string.IsNullOrWhiteSpace(semanticMemoryJson);

            if (hasMemory)
            {
                sb.Append("【LMSL 语义记忆】上次执行此步骤时采集的页面 DOM 结构（用于辅助 context 路由决策）:\n");
                sb.Append(semanticMemoryJson).Append("\n\n");
                sb.Append("【LMSL 路由规则】若语义记忆中存在 modals 且当前步骤涉及通用按钮（Confirm/Cancel/OK/Submit/Save/Delete），");
                sb.Append("应将 context 路由为 modal（按钮在 modal footer 内，不在 form 内）。\n\n");
            }
            if (hasHint)
            {
                sb.Append("当前步骤的结构化意图 (intent_hint，由标准化阶段产出，请优先遵循):\n");
                sb.Append(intentHintJson).Append("\n\n");
            }
            if (hasCtx)
            {
                sb.Append("前置步骤上下文 (结构化 case context):\n");
                sb.Append(caseContextJson).Append("\n\n");
            }
            sb.Append("当前操作需求: ").Append(stepDescription).Append("\n\n");
            sb.Append("请选择合适的MCP工具并提取参数。");
            if (hasHint)
            {
                // P1-Blocker Fix: 将"优先"增强为"强制路由"，防止 LLM 绕过 structured_intent_executor
                // 直接选 execute_script 生成脚本（导致 semantic_snapshot fast-path 无法触发）
                sb.Append(" 【强制路由】当 intent_hint 存在时，必须选择 structured_intent_executor 工具，");
                sb.Append("禁止选择 execute_script 直接生成脚本。");
                sb.Append("structured_intent_executor 内置语义快照 fast-path，定位更稳定、执行更快、更易维护。");
                sb.Append("将 intent_hint 的 context/action/target_type/label/value/column/row 等字段映射到 intent 参数。");
            }
            if (hasCtx)
            {
                sb.Append(" 若 intent_hint 缺失 label，从 case context 的 open_dropdown_label 继承。");
            }
            return sb.ToString();
        }

        /// <summary>
        /// P0-A: 计算 context 的 hash，用于路由缓存 key。
        /// 同一 step 在不同 context 下应路由不同，hash 变化时缓存自动 miss。
        /// 用 MD5 取前 8 位 hex，开销 < 1ms。
        /// </summary>
        private static string ComputeContextHash(string caseContextJson, string intentHintJson)
        {
            if (string.IsNullOrEmpty(caseContextJson) && string.IsNullOrEmpty(intentHintJson))
                return "";
            using (var md5 = System.Security.Cryptography.MD5.Create())
            {
                var raw = (caseContextJson ?? "") + "|" + (intentHintJson ?? "");
                var bytes = System.Text.Encoding.UTF8.GetBytes(raw);
                var hash = md5.ComputeHash(bytes);
                var sb = new System.Text.StringBuilder(8);
                for (int i = 0; i < 4; i++) sb.Append(hash[i].ToString("x2"));
                return sb.ToString();
            }
        }

        /// <summary>
        /// P0-A: 构建路由缓存 key。
        /// key = stepDescription.ToLower() + "|" + contextHash
        /// contextHash 为空时退化为旧 key（向后兼容）。
        /// </summary>
        private static string BuildCacheKey(string stepDescription, string contextHash)
        {
            var baseKey = stepDescription.Trim().ToLowerInvariant();
            return string.IsNullOrEmpty(contextHash) ? baseKey : baseKey + "|" + contextHash;
        }
    }

    /// <summary>
    /// 路由结果
    /// </summary>
    internal class ToolRouteResult
    {
        /// <summary>MCP 工具名称</summary>
        public string ToolName { get; set; }

        /// <summary>工具参数</summary>
        public Dictionary<string, object> Arguments { get; set; }

        /// <summary>匹配规则名称 (用于日志)</summary>
        public string RuleName { get; set; }
    }
}
