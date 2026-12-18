using System;
using System.Text.RegularExpressions;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Classifies NL step actions into form control operations (checkbox/radio select)
    /// vs read-only verification steps. Prevents misrouting to universal_verify_executor
    /// or dropdown select when the UI uses checkbox/radio groups.
    /// </summary>
    internal static class StepActionSemantics
    {
        private static readonly Regex QuotedTextRegex = new Regex(
            // P-Fix-CJKQuotes: support CJK quote chars ‘’“” in addition to ASCII quotes
            @"['""‘’“”]([^'""‘’“”]+)['""‘’“”]", RegexOptions.Compiled);

        private static readonly Regex FormRadioValueForQuestionPattern = new Regex(
            // P-Fix-CJKQuotes: support CJK quote chars ‘’“” in addition to ASCII quotes
            @"^select\s+(?:['""‘’“”](?<value>[^'""‘’“”]+)['""‘’“”]|(?<value>Yes|No))\s+for\s+['""‘’“”](?<label>[^'""‘’“”]+)['""‘’“”]\s*$",
            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.Compiled);

        /// <summary>
        /// OneForma Crowd Jobs list uses el-card layout (not table).
        /// Steps like "Select AutoJob-591683 job,Click LEARN MORE" must route to
        /// page/card context with value=job name and label=LEARN MORE.
        /// </summary>
        private static readonly Regex JobCardLearnMorePattern = new Regex(
            @"^select\s+(?:['""‘’“”](?<job>[^'""‘’“”]+)['""‘’“”]|(?<job>.+?))\s+job\s*,?\s*click\s+(?:['""‘’“”])?(?:learn\s*more)(?:['""‘’“”])?\s*$",
            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.Compiled);

        private static readonly Regex[] FormOptionOperationPatterns =
        {
            // P-Fix-CJKQuotes: all patterns support CJK quote chars ‘’“” in addition to ASCII quotes
            new Regex(@"^check\s+the\s+['""‘’“”][^'""‘’“”]+['""‘’“”]\s+(?:option|checkbox|radio)\b", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
            new Regex(@"^check\s+the\s+['""‘’“”][^'""‘’“”]+['""‘’“”]\s+option\s+(?:in|under|within)\b", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
            new Regex(@"^select\s+the\s+['""‘’“”][^'""‘’“”]+['""‘’“”]\s+option\s+(?:in|under|within)\b", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
            new Regex(@"^select\s+the\s+['""‘’“”][^'""‘’“”]+['""‘’“”]\s+(?:checkbox|radio)\b", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
            new Regex(@"^toggle\s+the\s+['""‘’“”][^'""‘’“”]+['""‘’“”]\s+(?:checkbox|switch|radio)\b", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
            new Regex(@"^勾选\s*['""‘’“”][^'""‘’“”]+['""‘’“”]", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
            new Regex(@"^勾选.+?(?:复选框|checkbox|选项|单选)", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
        };

        /// <summary>
        /// Pure wait steps with explicit duration (e.g., "等待时间10s", "wait 5 seconds",
        /// "等待 3 秒"). These should bypass VerifyEngine and route to the page template's
        /// wait handler, which correctly parses the duration and calls asyncio.sleep().
        ///
        /// Root cause: ReadOnlyStepPatterns includes "^wait\b" and "^等待", causing such steps
        /// to be routed to Universal VerifyEngine. VerifyEngine treats the action text as the
        /// expected page content (looking for "等待时间10s" on the page), which always fails
        /// because the action text is the wait intent, not a page assertion.
        /// </summary>
        private static readonly Regex[] PureWaitWithDurationPatterns =
        {
            // English: "wait 10s", "wait for 5 seconds", "wait 500ms", "wait 2 minutes"
            new Regex(@"^wait\b.*?\d+(?:\.\d+)?\s*(?:ms|s|sec|secs|second|seconds|m|min|minute|minutes)\b",
                RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
            // Chinese: "等待时间10s", "等待 5 秒", "等待 3 分钟", "等待时间 500ms"
            new Regex(@"^等待(?:时间)?\s*\d+(?:\.\d+)?\s*(?:ms|s|秒|分钟|分)",
                RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
        };

        /// <summary>
        /// Wait-to-load directives without explicit duration (e.g., "等待页面加载完成",
        /// "等待页面加载", "wait for page load", "等待加载完成"). These are NOT verification
        /// steps — they direct the system to wait for page readiness. They must bypass
        /// VerifyEngine because VerifyEngine would treat the action text as expected page
        /// content (looking for "等待页面加载完成" on the page), which always fails.
        ///
        /// Unlike PureWaitWithDuration, these steps have no duration to parse. The wait
        /// handler should fall back to Playwright's default load state wait
        /// (page.wait_for_load_state with "networkidle" or "domcontentloaded").
        ///
        /// IMPORTANT: Pattern must require "加载" (loading) keyword to avoid false match on
        /// table-cell wait steps like "等待表格首行'Import Status'列显示'Completed'" —
        /// the latter contains "complete" but is a table-cell assertion, NOT a page-load
        /// directive. Without the "加载" requirement, wait_until table steps would be
        /// wrongly bypassed and never reach VerifyEngine.
        /// </summary>
        private static readonly Regex[] WaitToLoadPatterns =
        {
            // Chinese: "等待页面加载完成", "等待页面加载", "等待加载完成", "等待页面加载"
            // MUST contain 加载 (loading) — NOT just 完成/complete (which could be table cell value)
            new Regex(@"^等待.*加载",
                RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
            // English: "wait for page load", "wait for page to load", "wait until page loads"
            new Regex(@"^wait\b.*\bpage\b.*\bload",
                RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
        };

        /// <summary>
        /// Checkbox/radio form control selection (not dropdown, not verify).
        /// </summary>
        internal static bool IsFormControlSelection(string action) =>
            IsFormOptionOperation(action) || IsFormRadioValueForQuestion(action);

        /// <summary>
        /// P-Fix-LockVarAction: Infer action type from step.Action text when IntentHint.Action
        /// is empty (lock mode with no/empty hint in DB). Returns lowercase action verb:
        /// select/fill/click/verify/navigate/wait/hover/scroll, or "" if unknown.
        ///
        /// Root cause: lock mode steps use step.ParsedIntentHint from DB, which may lack the
        /// "action" field. Without this fallback, StepVariableActions records action="" for all
        /// steps, causing InjectCrossStepValues to skip ALL step values (inputActions.Contains("")
        /// = false) → expected_values empty → verify "new combination appears in table" fails
        /// with "Visibility mismatch for: " (no label to search).
        ///
        /// Evidence: runGuid=d4ca5751 Step10 verify failed. Standard mode (19c33508) succeeded
        /// because LLM routing populated IntentHint.Action correctly from step.Action text.
        /// </summary>
        internal static string InferActionType(string action)
        {
            if (string.IsNullOrWhiteSpace(action))
                return "";
            var text = action.Trim().ToLowerInvariant();

            // Order matters: check more specific patterns first
            if (text.StartsWith("verify ") || text.StartsWith("assert ") || text.StartsWith("check ")
                || text.StartsWith("验证") || text.StartsWith("检查") || text.StartsWith("断言"))
                return "verify";
            if (text.StartsWith("select ") || text.StartsWith("choose ")
                || text.StartsWith("选择") || text.StartsWith("勾选"))
                return "select";
            if (text.StartsWith("fill ") || text.StartsWith("enter ") || text.StartsWith("type ")
                || text.StartsWith("input ") || text.StartsWith("set ")
                || text.StartsWith("填写") || text.StartsWith("输入"))
                return "fill";
            if (text.StartsWith("click ") || text.StartsWith("tap ")
                || text.StartsWith("点击") || text.StartsWith("按下"))
                return "click";
            if (text.StartsWith("navigate ") || text.StartsWith("go to ")
                || text.StartsWith("open ") || text.StartsWith("访问") || text.StartsWith("导航"))
                return "navigate";
            if (text.StartsWith("wait ") || text.StartsWith("等待"))
                return "wait";
            if (text.StartsWith("hover ") || text.StartsWith("悬停"))
                return "hover";
            if (text.StartsWith("scroll ") || text.StartsWith("滚动"))
                return "scroll";
            return "";
        }

        /// <summary>
        /// Backward-compatible alias.
        /// </summary>
        internal static bool IsFormOptionOperation(string action)
        {
            if (string.IsNullOrWhiteSpace(action))
                return false;

            var text = action.Trim();
            if (IsVerificationAssertion(text))
                return false;

            if (HasDropdownContext(text))
                return false;

            if (IsFormRadioValueForQuestion(text))
                return true;

            foreach (var pattern in FormOptionOperationPatterns)
            {
                if (pattern.IsMatch(text))
                    return true;
            }

            if (Regex.IsMatch(text, @"\b(checkbox|radio\s+button|复选框|单选框|单选按钮)\b", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant)
                && Regex.IsMatch(text, @"^(check|select|toggle|勾选)\b", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
            {
                return true;
            }

            return false;
        }

        /// <summary>
        /// OneForma Yes/No question pattern: Select Yes for 'Is Certification Required?'
        /// </summary>
        internal static bool IsFormRadioValueForQuestion(string action)
        {
            if (string.IsNullOrWhiteSpace(action))
                return false;

            var text = action.Trim();
            if (HasDropdownContext(text))
                return false;

            return FormRadioValueForQuestionPattern.IsMatch(text);
        }

        internal static bool IsVerificationAssertion(string action)
        {
            if (string.IsNullOrWhiteSpace(action))
                return false;

            var text = action.Trim();

            if (Regex.IsMatch(text, @"^check\s+(that|if|whether)\b", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                return true;

            if (Regex.IsMatch(text,
                    @"^check\s+(the\s+)?(page|field|form|table|status|value|result|column|row|cell|message|error|notification|dropdown|button|link|tab)\b",
                    RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                return true;

            if (Regex.IsMatch(text,
                    @"^check\s+.+\s+(is|are|was|were)\s+(visible|hidden|enabled|disabled|checked|unchecked|selected|displayed|shown|present|correct|equal)\b",
                    RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                return true;

            /* P-Fix-CJKKeywords: 中英文双语 — "检查..." 验证断言正则
             * 对应上方三条英文 "check ..." 正则，补充中文 "检查..." 模式。
             * 中文无空格分词，用 ^检查 起始匹配 + 语义关键词。 */
            if (Regex.IsMatch(text, @"^检查\s*(是否|有没有)", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                return true;
            if (Regex.IsMatch(text, @"^检查\s*(页面|字段|表单|表格|状态|值|结果|列|行|单元格|消息|错误|通知|下拉|按钮|链接|标签)", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                return true;
            if (Regex.IsMatch(text, @"^检查\s*.+\s*(是|为)\s*(可见|隐藏|启用|禁用|选中|未选中|已选|显示|存在|正确|相等)", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                return true;

            if (Regex.IsMatch(text, @"^(verify|validate|assert|确认|验证)\b", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant))
                return true;

            return false;
        }

        internal static bool HasDropdownContext(string action)
        {
            if (string.IsNullOrWhiteSpace(action))
                return false;

            return Regex.IsMatch(action,
                @"\b(dropdown|drop-down|combo\s*box|combobox|select\s+list|下拉框|下拉列表|from\s+the\s+['""][^'""]+['""]\s+dropdown)\b",
                RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
        }

        /// <summary>
        /// Detects pure wait steps with explicit duration (e.g., "等待时间10s", "wait 5 seconds").
        /// These are NOT verification steps — they are sleep directives and must route to the
        /// page template's wait handler (which parses duration and calls asyncio.sleep()).
        /// </summary>
        internal static bool IsPureWaitWithDuration(string action)
        {
            if (string.IsNullOrWhiteSpace(action))
                return false;

            var text = action.Trim();
            foreach (var pattern in PureWaitWithDurationPatterns)
            {
                if (pattern.IsMatch(text))
                    return true;
            }
            return false;
        }

        /// <summary>
        /// Detects wait-to-load directives without explicit duration (e.g., "等待页面加载完成",
        /// "wait for page load"). Unlike PureWaitWithDuration, these steps have no duration to
        /// parse. The wait handler falls back to Playwright's default load state wait.
        /// </summary>
        internal static bool IsWaitToLoadDirective(string action)
        {
            if (string.IsNullOrWhiteSpace(action))
                return false;

            var text = action.Trim();
            foreach (var pattern in WaitToLoadPatterns)
            {
                if (pattern.IsMatch(text))
                    return true;
            }
            return false;
        }

        /// <summary>
        /// Detects wait-action steps that should use the "wait_until" assertion type in
        /// VerifyEngine (e.g., "等待表格首行'Import Status'列显示'Completed'").
        ///
        /// This is BROADER than IsWaitToLoadDirective — it matches any action starting with
        /// "等待" or "wait". Used by VerifyIntentBuilder.Build to set assertion.type="wait_until"
        /// when context=table. Steps that match IsPureWaitWithDuration or IsWaitToLoadDirective
        /// bypass VerifyEngine entirely (never reach VerifyIntentBuilder), so there's no
        /// conflict — IsWaitAction is only checked for steps that DO enter VerifyEngine.
        ///
        /// Examples:
        ///   "等待表格首行'Import Status'列显示'Completed'" → true (table-cell wait_until)
        ///   "验证表格首行'Import Status'列显示'In Progress'" → false (starts with 验证)
        ///   "等待页面加载完成" → true, but bypasses VerifyEngine (IsWaitToLoadDirective)
        ///   "等待时间10s" → true, but bypasses VerifyEngine (IsPureWaitWithDuration)
        /// </summary>
        internal static bool IsWaitAction(string action)
        {
            if (string.IsNullOrWhiteSpace(action))
                return false;
            var text = action.Trim();
            return text.StartsWith("等待", StringComparison.Ordinal)
                || text.StartsWith("wait", StringComparison.OrdinalIgnoreCase);
        }

        /// <summary>
        /// Text heuristic for wait steps that describe a table-cell condition but
        /// carry no (or a degraded) intent hint. "等待表格首行'Import Status'列显示
        /// 'Completed'" must keep entering VerifyEngine for the wait_until assertion
        /// even when the hint is missing, so P-Fix-WaitNoTarget must not bypass it.
        /// </summary>
        private static bool LooksLikeTableCellWait(string action)
        {
            if (string.IsNullOrWhiteSpace(action))
                return false;
            var text = action.Trim();
            if (text.Contains("表格", StringComparison.Ordinal)
                || text.Contains("列", StringComparison.Ordinal))
                return true;
            if (text.Contains("行", StringComparison.Ordinal)
                && (text.Contains("显示", StringComparison.Ordinal)
                    || text.Contains("出现", StringComparison.Ordinal)))
                return true;
            var lower = text.ToLowerInvariant();
            bool hasTableNoun = lower.Contains("table") || lower.Contains("row")
                || lower.Contains("column");
            bool hasShowVerb = lower.Contains("show") || lower.Contains("display")
                || lower.Contains("visible") || lower.Contains("contain");
            return hasTableNoun && hasShowVerb;
        }

        internal static bool ShouldBypassVerifyEngine(TestStep step)
        {
            if (step == null)
                return false;

            if (IsFormControlSelection(step.Action))
                return true;

            // Pure wait steps with duration (e.g., "等待时间10s") must bypass VerifyEngine.
            // VerifyEngine would try to find "等待时间10s" text on the page (which doesn't exist),
            // causing spurious failures. The page template's wait handler correctly parses
            // the duration and performs asyncio.sleep().
            if (IsPureWaitWithDuration(step.Action))
                return true;

            // Wait-to-load directives (e.g., "等待页面加载完成") must bypass VerifyEngine.
            // VerifyEngine would treat "等待页面加载完成" as expected page text and fail with
            // "Text not found: 等待页面加载完成". The wait handler uses Playwright's
            // page.wait_for_load_state to wait for actual page readiness.
            if (IsWaitToLoadDirective(step.Action))
                return true;

            // P-Fix-WaitNoTarget: wait steps with no concrete element target (e.g. "wait page")
            // must bypass VerifyEngine. IsReadOnlyStep("wait page") matches ^wait\b, so the step
            // enters VerifyIntentBuilder which emits a verify intent with target.type=body, no
            // label and context inferred as "page" → VerifyEngine asserts visibility of a
            // non-existent body target → spurious "Element '' should be visible but is not
            // visible" (VISIBILITY_MISMATCH).
            // Evidence: case 1022268442033655808 (Move TM/TB/SG) step1 "wait page" — the
            // case-level TSC skeleton carries no intent_hint, and the engine received
            // {"action":"verify","expectation":"wait page","target":{"type":"body",...}}.
            // Note IsWaitToLoadDirective("wait page") is false because the English pattern
            // requires the word "load", so the directive bypass above does not catch it.
            // After bypass, structured_intent_executor normalizes the action to "wait" and the
            // page template's wait block performs the default load wait — correct semantics.
            // Table-cell waits (context=table / column set) still enter VerifyEngine for the
            // wait_until assertion; element waits with a label/value keep legacy routing.
            if (IsWaitAction(step.Action))
            {
                var waitHint = step.ParsedIntentHint;
                bool hasTableTarget = waitHint != null &&
                    (string.Equals(waitHint.Context, "table", StringComparison.OrdinalIgnoreCase)
                     || !string.IsNullOrEmpty(waitHint.Column));
                bool hasElementTarget = waitHint != null &&
                    (!string.IsNullOrEmpty(waitHint.Label) || !string.IsNullOrEmpty(waitHint.Value))
                    // target_type=page marks a page-level wait — its "label" is a
                    // descriptive caption (e.g. 页面 from the standardizer), not a
                    // locatable element (evidence: Move TM run-level hint
                    // {"action":"wait","target_type":"page","label":"页面"}).
                    && !string.Equals(waitHint.TargetType, "page", StringComparison.OrdinalIgnoreCase);
                if (!hasTableTarget && !hasElementTarget &&
                    !LooksLikeTableCellWait(step.Action))
                    return true;
            }

            var hint = step.ParsedIntentHint;
            if (hint == null)
                return false;

            if (string.Equals(hint.Action, "toggle", StringComparison.OrdinalIgnoreCase))
                return true;

            if (string.Equals(hint.Action, "select", StringComparison.OrdinalIgnoreCase)
                && IsCheckboxOrRadio(hint.TargetType))
                return true;

            if (IsCheckboxOrRadio(hint.TargetType) && !string.IsNullOrEmpty(hint.Value))
                return true;

            return false;
        }

        internal static bool IsJobCardLearnMoreStep(string action) =>
            !string.IsNullOrWhiteSpace(action) && JobCardLearnMorePattern.IsMatch(action.Trim());
        internal static IntentHint ApplyOperationCorrections(string action, IntentHint hint)
        {
            if (IsJobCardLearnMoreStep(action))
            {
                hint ??= new IntentHint();
                var match = JobCardLearnMorePattern.Match(action.Trim());
                hint.Action = "click";
                hint.TargetType = "link";
                hint.Context = "page";
                hint.Label = "LEARN MORE";
                hint.Value = match.Groups["job"].Value.Trim();
                hint.Expected = null;
                return hint;
            }

            if (IsFormRadioValueForQuestion(action))
            {
                hint ??= new IntentHint();
                var match = FormRadioValueForQuestionPattern.Match(action.Trim());
                hint.Action = "select";
                hint.TargetType = "radio";
                hint.Context = NormalizeFormContext(hint.Context);
                hint.Value = match.Groups["value"].Value.Trim();
                hint.Label = match.Groups["label"].Value.Trim();
                hint.Expected = null;
                return hint;
            }

            if (!IsFormOptionOperation(action))
                return hint;

            hint ??= new IntentHint();

            var (optionValue, sectionLabel) = ExtractFormOptionParts(action);
            var controlType = InferControlType(action);

            hint.Action = "select";
            hint.TargetType = controlType;
            hint.Context = NormalizeFormContext(hint.Context);

            if (!string.IsNullOrEmpty(optionValue))
                hint.Value = optionValue;
            if (!string.IsNullOrEmpty(sectionLabel))
                hint.Label = sectionLabel;
            else if (string.IsNullOrEmpty(hint.Label) && !string.IsNullOrEmpty(optionValue))
                hint.Label = optionValue;

            hint.Expected = null;
            return hint;
        }

        /// <summary>
        /// P-Fix-NullIntentHint: When ParsedIntentHint is null (e.g., Standard Run LLM
        /// didn't output intent_hint, or intent_hint was invalid JSON), infer basic
        /// IntentHint from the Action text. This is a fallback — not as precise as
        /// LLM-generated intent_hint, but prevents total routing failure (e.g.,
        /// "click navigation menu" being routed as "click text" → "Text not found").
        /// </summary>
        internal static IntentHint InferIntentHintFromAction(string action)
        {
            if (string.IsNullOrWhiteSpace(action)) return null;
            var lower = action.ToLowerInvariant();
            var hint = new IntentHint();

            var quotes = new System.Collections.Generic.List<string>();
            foreach (Match m in QuotedTextRegex.Matches(action))
                quotes.Add(m.Groups[1].Value.Trim());

            /* 1. Navigation menu: "点击导航栏中'X'" / "点击导航'X'" / "click menu 'X'"
             * P-Fix-MenuLabel: Use Label (not Value) so EAD hard override matches the
             * successful IntentHintOverride path (e.g., 'Video Translation Projects' →
             * 'Video Translation'). EAD alias lookup prefers Label; setting Label here
             * ensures the EAD record is hit and the ActualLabel override is applied.
             *
             * P-Fix-SelectNavigator: also match "Select 'X' in project navigator" —
             * the case_importer prepends this as Step 1 for every case. Without this
             * pattern, InferIntentHintFromAction returns null for Step 1, causing
             * IntentDirect fallback to fail → "IntentDirect fallback unavailable"
             * after B4 blocks the LLM-generated script. Evidence: 80/256 cases failed
             * at Step 1 with "Script blocked by B4 static security check". */
            if (lower.Contains("导航栏") || lower.Contains("导航")
                || lower.Contains("menu") || lower.Contains("navigator"))
            {
                hint.Context = "menu";
                hint.Action = "click";
                hint.TargetType = "menu_item";
                if (quotes.Count > 0) hint.Label = quotes[0];
                return hint;
            }

            /* 2. Fill input. Two formats with OPPOSITE quote order:
             *   - English (case_generator_v2): "Fill 'VALUE' into the input field with label or placeholder 'LABEL'"
             *     -> quotes[0]=VALUE, quotes[1]=LABEL
             *   - Chinese: "在'LABEL'文本框输入'VALUE'" / "在'LABEL'中输入'VALUE'"
             *     -> quotes[0]=LABEL, quotes[1]=VALUE
             * Bug fix (2026-07-29): Previous code unconditionally used Label=quotes[0],
             * Value=quotes[1], which only suited the Chinese format. The English format
             * from case_generator_v2._build_fill_step was reversed -> MCP searched for
             * label=VALUE (e.g. "{AutoTest-Modal-1785324741}") -> Input not found.
             * Evidence: runGuid=ad40d443 Step5 Fill '{AutoTest-Modal-1785324741}' into
             * the input field with label or placeholder 'Test Case ID' -> inferred
             * label={AutoTest-Modal-1785324741}/value=Test Case ID (WRONG). */
            if (lower.Contains("输入") || lower.Contains("input") || lower.Contains("fill")
                || lower.Contains("enter") || lower.Contains("type"))
            {
                hint.Context = "form";
                hint.Action = "fill";
                hint.TargetType = "input";
                if (quotes.Count >= 2)
                {
                    /* English format detection: "fill 'X' into ... label or placeholder 'Y'"
                     * Sentinel: action contains "into" AND ("label or placeholder" OR "label").
                     * When matched, quotes[0]=VALUE, quotes[1]=LABEL. */
                    bool englishFillFormat = lower.Contains("into")
                        && (lower.Contains("label or placeholder") || lower.Contains("label"));
                    if (englishFillFormat)
                    {
                        hint.Value = quotes[0];
                        hint.Label = quotes[1];
                    }
                    else
                    {
                        /* Chinese format: 在'LABEL'文本框输入'VALUE' */
                        hint.Label = quotes[0];
                        hint.Value = quotes[1];
                    }
                }
                else if (quotes.Count == 1) hint.Value = quotes[0];
                return hint;
            }

            /* 3. Verify table cell: "验证表格第一行'X'列是'Y'" */
            if ((lower.Contains("验证") || lower.Contains("verify"))
                && (lower.Contains("表格") || lower.Contains("table")))
            {
                hint.Context = "table";
                hint.Action = "verify";
                hint.TargetType = "cell";
                if (lower.Contains("第一行") || lower.Contains("首行") || lower.Contains("first row"))
                    hint.Row = "first";
                /* Column name: first quoted string before "列" / "column" */
                var colMatch = Regex.Match(action, @"['""‘’“”]([^'""‘’“”]+)['""‘’“”]\s*(?:列|column)", RegexOptions.IgnoreCase);
                if (colMatch.Success) hint.Column = colMatch.Groups[1].Value.Trim();
                else if (quotes.Count > 0) hint.Column = quotes[0];
                /* Expected value: last quoted string (the value to check) */
                if (quotes.Count > 0) hint.Value = quotes[quotes.Count - 1];
                hint.Expected = lower.Contains("不包含") || lower.Contains("not contain") ? false : true;
                return hint;
            }

            /* 4. Click table row action: "点击表格第一行'Edit'" */
            if ((lower.Contains("点击") || lower.Contains("click"))
                && (lower.Contains("表格") || lower.Contains("table")))
            {
                hint.Context = "table";
                hint.Action = "click";
                hint.TargetType = "icon";
                if (lower.Contains("第一行") || lower.Contains("首行") || lower.Contains("first row"))
                    hint.Row = "first";
                if (quotes.Count > 0) hint.Label = quotes[0];
                return hint;
            }

            /* 5. Wait: "等待时间N秒" / "wait N seconds" */
            if (lower.Contains("等待") || lower.Contains("wait"))
            {
                hint.Context = "page";
                hint.Action = "wait";
                hint.TargetType = "body";
                return hint;
            }

            /* 6. Click button: "点击'X'按钮" / "click 'X' button" */
            if ((lower.Contains("点击") || lower.Contains("click")) && lower.Contains("按钮"))
            {
                hint.Context = "page";
                hint.Action = "click";
                hint.TargetType = "button";
                if (quotes.Count > 0) hint.Label = quotes[0];
                return hint;
            }

            /* 7. Click text: "点击'X'文本" / "click 'X' text" */
            if ((lower.Contains("点击") || lower.Contains("click"))
                && (lower.Contains("文本") || lower.Contains("text")))
            {
                hint.Context = "page";
                hint.Action = "click";
                hint.TargetType = "text";
                if (quotes.Count > 0) hint.Value = quotes[0];
                return hint;
            }

            /* 8. Generic click: "点击'X'" */
            if (lower.Contains("点击") || lower.Contains("click"))
            {
                hint.Context = "page";
                hint.Action = "click";
                hint.TargetType = "button";
                if (quotes.Count > 0) hint.Label = quotes[0];
                return hint;
            }

            /* 9. Verify: "验证'X'不包含'Y'" / "verify 'X'" */
            if (lower.Contains("验证") || lower.Contains("verify"))
            {
                hint.Context = "page";
                hint.Action = "verify";
                hint.TargetType = "text";
                if (quotes.Count > 0) hint.Label = quotes[0];
                if (quotes.Count > 1) hint.Value = quotes[1];
                hint.Expected = lower.Contains("不包含") || lower.Contains("not contain") ? false : true;
                return hint;
            }

            return null; /* Can't infer — let LLM handle */
        }

        internal static (string OptionValue, string SectionLabel) ExtractFormOptionParts(string action)
        {
            if (string.IsNullOrWhiteSpace(action))
                return (null, null);

            var matches = QuotedTextRegex.Matches(action);
            if (matches.Count == 0)
                return (null, null);

            var optionValue = matches[0].Groups[1].Value.Trim();
            string sectionLabel = matches.Count >= 2 ? matches[1].Groups[1].Value.Trim() : null;

            if (string.IsNullOrEmpty(sectionLabel))
            {
                // P-Fix-CJKQuotes: support CJK quote chars ‘’“” in addition to ASCII quotes
                var sectionMatch = Regex.Match(action,
                    @"\b(?:under|in|within)\s+(?:the\s+)?['""‘’“”]?([^'""‘’“”\r\n]+?)['""‘’“”]?(?:\s+section|\s*$|\s+area|\s+group)",
                    RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
                if (sectionMatch.Success)
                {
                    var candidate = sectionMatch.Groups[1].Value.Trim();
                    if (!string.Equals(candidate, optionValue, StringComparison.OrdinalIgnoreCase))
                        sectionLabel = candidate;
                }
            }

            return (optionValue, sectionLabel);
        }

        private static string InferControlType(string action)
        {
            // P-Fix-CJKKeywords: 中英文双语 — radio/单选/单选框/单选按钮
            if (Regex.IsMatch(action ?? "", @"\bradio\b", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant)
                || (action ?? "").Contains("单选"))
                return "radio";
            return "checkbox";
        }

        private static string NormalizeFormContext(string context)
        {
            if (string.IsNullOrWhiteSpace(context)
                || string.Equals(context, "page", StringComparison.OrdinalIgnoreCase))
                return "form";
            return context;
        }

        private static bool IsCheckboxOrRadio(string targetType)
        {
            return string.Equals(targetType, "checkbox", StringComparison.OrdinalIgnoreCase)
                || string.Equals(targetType, "radio", StringComparison.OrdinalIgnoreCase);
        }
    }
}
