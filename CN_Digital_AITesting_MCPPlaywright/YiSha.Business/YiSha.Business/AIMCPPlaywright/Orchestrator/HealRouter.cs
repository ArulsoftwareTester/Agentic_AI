using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Bundles all inputs to <see cref="HealRouter.Classify"/> into a single
    /// context object so that <see cref="HealRule"/> predicates and strategy
    /// selectors can be written as pure functions of one parameter.
    /// </summary>
    internal record HealContext(
        HealSignal Signal,
        string StepAction,
        string ErrorMsg,
        IntentHint IntentHint,
        CaseExecutionContext CaseContext
    )
    {
        /// <summary>
        /// Lowercased error message for case-insensitive matching.
        /// Equivalent to the local <c>err</c> variable in the original
        /// <c>ClassifyInternal</c>. Computed lazily on each access.
        /// </summary>
        public string LoweredError => (ErrorMsg ?? "").ToLowerInvariant();
    }

    /// <summary>
    /// A single heal rule with an explicit priority. Rules are evaluated in
    /// priority order (lower number = higher priority). Two rules with the
    /// same priority cause a runtime check failure in
    /// <see cref="HealRouter.BuildRules"/> (throws InvalidOperationException).
    /// </summary>
    internal record HealRule(
        string Name,
        int Priority,
        Func<HealContext, bool> Predicate,
        Func<HealContext, HealStrategy> Strategy
    );

    /// <summary>
    /// P1-HealRouter: unified self-healing dispatcher.
    /// After audit_dom collection and before heal dispatch, classifies the
    /// failure root cause and decides which path to take:
    ///   - AutoHealScript: state issue (dropdown closed / skeleton visible / spinner loading)
    ///   - LmslReRoute:    routing issue (modals exist + generic button not in form → re-route context)
    ///   - CorrectType:    type misidentification (e.g. checkbox→card)
    ///   - FailFast:        cascaded failure early-fail (Step N-1 nav warning caused Step N to fail)
    ///   - DefaultRetry:   fallback (LLM regenerates script)
    ///
    /// Wave 3 Task 10: refactored from implicit if-else chain to an explicit
    /// <see cref="List{HealRule}"/> ordered by Priority. This makes the rule
    /// order testable and prevents accidental priority regressions.
    /// </summary>
    public static class HealRouter
    {
        /// <summary>
        /// Generic button keywords: Confirm/Cancel/OK/Submit/Save/Delete etc.
        /// These buttons appear in different contexts (form/modal) and are
        /// prone to routing errors.
        /// </summary>
        private static readonly HashSet<string> GenericButtonKeywords = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "confirm", "cancel", "ok", "submit", "save", "delete",
            "确定", "取消", "提交", "保存", "删除", "确认"
        };

        /// <summary>
        /// Explicit rule list, ordered by Priority (ascending). Built once at
        /// class initialization. Duplicate priorities throw in <see cref="BuildRules"/>.
        /// </summary>
        private static readonly List<HealRule> _rules = BuildRules();

        /// <summary>
        /// Builds the rule list, validates no duplicate priorities, and sorts
        /// by priority (ascending = highest priority first).
        /// </summary>
        private static List<HealRule> BuildRules()
        {
            // ── Cross-reference: harness knowledge base ──────────────────
            // The harness pipeline has a parallel knowledge base at:
            //   CN_Digital_AITesting_MCPPlaywrightCMP/scripts/semantic_harness/
            //   _80_heal/executor_routing_knowledge.py
            // It contains ACTION_AMBIGUITY_ZONE, ROUTING_RULES, and
            // ROUTING_ERROR_PATTERNS. When a routing error is suspected
            // (e.g. "Select not found"), consult the MCP endpoint:
            //   GET /api/diagnosis/routing-fix?error_message=...&project=...
            // which calls executor_routing_knowledge.suggest_routing_fix().
            // The rules below are RUNTIME heuristics; the harness knowledge
            // base is the STATIC source of truth for routing fix targets.
            // See also: TroubleShootSOP.tsx breakpoints B1-B15.
            var rules = new List<HealRule>
            {
                /* Priority 10: Cascaded failure — Step N-1 NVR warning caused
                 * Step N to fail. URL still equals url_before, so retrying
                 * Step N is pointless. Must be checked before everything else. */
                new HealRule("CascadedFailure", 10,
                    ctx => ctx.CaseContext != null && IsCascadedFailure(ctx.CaseContext),
                    ctx => Decide(ctx, HealStrategy.FailFast,
                        $"cascaded failure: Step{ctx.CaseContext.LastNavWarningStepNo} had NVR warning, " +
                        $"current URL still equals url_before ({TruncateUrl(ctx.CaseContext.CurrentUrl, 80)})")),

                /* Priority 20: Null signal — cannot classify, fall through to default.
                 * Must be before any rule that accesses Signal properties. */
                new HealRule("NullSignal", 20,
                    ctx => ctx.Signal == null,
                    ctx => Decide(ctx, HealStrategy.DefaultRetry, "signal is null")),

                /* Priority 30: IntentHint radio/checkbox in modal → CorrectType (structural).
                 * Replaces old errorMsg.Contains("radio"/"checkbox") string matching. */
                new HealRule("IntentHintRadioCheckboxInModal", 30,
                    ctx => ctx.IntentHint != null && ctx.Signal.HasModal &&
                           IsRadioOrCheckbox(ctx.IntentHint.TargetType),
                    ctx => Decide(ctx, HealStrategy.CorrectType,
                        $"intentHint.TargetType={(ctx.IntentHint.TargetType ?? "").ToLowerInvariant()} in modal → CorrectType (structural)")),

                /* Priority 40: Rule 1 — modals exist + generic button not in form → LmslReRoute.
                 * Strategic core: routing errors heal within the same run.
                 * Combines original sub-branches A (inModal && !inForm) and
                 * B (!inForm && !inModal) into one rule; the Strategy selector
                 * chooses the appropriate log reason. */
                new HealRule("ModalGenericButtonNotInForm", 40,
                    ctx => ctx.Signal.HasModal &&
                           IsGenericButtonAction(ctx.StepAction) &&
                           !string.IsNullOrEmpty(ExtractTargetButton(ctx.StepAction)) &&
                           !ButtonInForm(ctx.Signal, ctx.StepAction),
                    ctx =>
                    {
                        string targetButton = ExtractTargetButton(ctx.StepAction);
                        bool inModal = ctx.Signal.ModalButtons.Any(b =>
                            b.IndexOf(targetButton, StringComparison.OrdinalIgnoreCase) >= 0);
                        if (inModal)
                        {
                            return Decide(ctx, HealStrategy.LmslReRoute,
                                $"button '{targetButton}' in modal({ctx.Signal.ModalButtons.Count}) not in form({ctx.Signal.FormButtons.Count})");
                        }
                        return Decide(ctx, HealStrategy.LmslReRoute,
                            $"modals exist but '{targetButton}' not found in form/modal — try modal route");
                    }),

                /* Priority 50: Rule 1.5a — modal open + non-select/form/button +
                 * visibility error + verify action → CorrectType (keep modal open).
                 * verify targets may be inside the modal; closing it loses the target. */
                new HealRule("ModalBlockedVerify", 50,
                    ctx => ctx.Signal.HasModal &&
                           !IsSelectAction(ctx.StepAction) &&
                           !IsFormAction(ctx.StepAction) &&
                           !IsButtonAction(ctx.StepAction) &&
                           ErrMatchesVisibility(ctx.LoweredError) &&
                           IsVerifyAction(ctx.StepAction),
                    ctx => Decide(ctx, HealStrategy.CorrectType,
                        "verify action + modal open + not-found — target likely in modal, correct context=table→modal (keep modal open)")),

                /* Priority 60: Rule 1.5b — modal open + non-select/form/button +
                 * visibility error + non-verify action → LmslReRoute (handle modal first). */
                new HealRule("ModalBlockedNonVerify", 60,
                    ctx => ctx.Signal.HasModal &&
                           !IsSelectAction(ctx.StepAction) &&
                           !IsFormAction(ctx.StepAction) &&
                           !IsButtonAction(ctx.StepAction) &&
                           ErrMatchesVisibility(ctx.LoweredError) &&
                           !IsVerifyAction(ctx.StepAction),
                    ctx => Decide(ctx, HealStrategy.LmslReRoute,
                        "modal open + non-select/form/button action blocked by modal — re-route to handle modal first")),

                /* Priority 70: Rule 1.6 — table not found error → DefaultRetry.
                 * Must be before rule 2 (ant-select) to avoid misrouting table
                 * errors to dropdown preamble. */
                new HealRule("TableNotFound", 70,
                    ctx => ErrMatchesTableNotFound(ctx.LoweredError),
                    ctx => Decide(ctx, HealStrategy.DefaultRetry,
                        "table not found on page — dropdown preamble cannot fix, need LLM regenerate")),

                /* Priority 80: Rule 2 — AntDesign dropdown closed → AutoHealScript */
                new HealRule("AntSelectClosed", 80,
                    ctx => ctx.Signal.AntSelectCount > 0 && ctx.Signal.AntSelectDropdownOpenCount == 0,
                    ctx => Decide(ctx, HealStrategy.AutoHealScript,
                        $"ant-select closed ({ctx.Signal.AntSelectCount} select, 0 dropdown open)")),

                /* Priority 90: Rule 3 — ElementPlus dropdown closed → AutoHealScript */
                new HealRule("ElSelectClosed", 90,
                    ctx => ctx.Signal.ElSelectCount > 0 && ctx.Signal.ElSelectDropdownOpenCount == 0,
                    ctx => Decide(ctx, HealStrategy.AutoHealScript,
                        $"el-select closed ({ctx.Signal.ElSelectCount} select, 0 dropdown open)")),

                /* Priority 100: Rule 4 — skeleton visible → AutoHealScript */
                new HealRule("SkeletonVisible", 100,
                    ctx => ctx.Signal.SkeletonCount > 0,
                    ctx => Decide(ctx, HealStrategy.AutoHealScript,
                        $"skeleton visible ({ctx.Signal.SkeletonCount} skeleton-box)")),

                /* Priority 110: Rule 5 — spinner loading → AutoHealScript */
                new HealRule("SpinnerVisible", 110,
                    ctx => ctx.Signal.SpinnerCount > 0,
                    ctx => Decide(ctx, HealStrategy.AutoHealScript,
                        $"spinner visible ({ctx.Signal.SpinnerCount} ms-Spinner)")),

                /* Priority 120: Rule 6 — navigate step + target menu not in MenuItems → LmslReRoute */
                new HealRule("NavigateTargetNotFound", 120,
                    ctx => IsNavigateAction(ctx.StepAction) &&
                           ctx.Signal.MenuItems.Count > 0 &&
                           !string.IsNullOrEmpty(ExtractNavigateTarget(ctx.StepAction)) &&
                           !MenuItemsContain(ctx.Signal.MenuItems, ExtractNavigateTarget(ctx.StepAction)),
                    ctx => Decide(ctx, HealStrategy.LmslReRoute,
                        $"navigate target '{ExtractNavigateTarget(ctx.StepAction)}' not in MenuItems({ctx.Signal.MenuItems.Count})")),

                /* Priority 130: Rule 7 — table_* action + no table → AutoHealScript */
                new HealRule("TableActionNoTable", 130,
                    ctx => IsTableAction(ctx.StepAction) && ctx.Signal.TableCount == 0,
                    ctx => Decide(ctx, HealStrategy.AutoHealScript, "table_* action but no table found")),

                /* Priority 140: Rule 9a — checkbox not found + recommended-item exists → CorrectType */
                new HealRule("CheckboxNotFoundWithRecommendedItem", 140,
                    ctx => ctx.LoweredError.Contains("checkbox") &&
                           ctx.LoweredError.Contains("not found") &&
                           ctx.Signal.RecommendedItemCount > 0,
                    ctx => Decide(ctx, HealStrategy.CorrectType,
                        $"checkbox not found but recommended-item exists ({ctx.Signal.RecommendedItemCount}) " +
                        "— type=checkbox is wrong, correct to card")),

                /* Priority 150: Rule 9b — switch not found + recommended-item exists → CorrectType */
                new HealRule("SwitchNotFoundWithRecommendedItem", 150,
                    ctx => ctx.LoweredError.Contains("switch") &&
                           ctx.LoweredError.Contains("not found") &&
                           ctx.Signal.RecommendedItemCount > 0,
                    ctx => Decide(ctx, HealStrategy.CorrectType,
                        $"switch not found but recommended-item exists ({ctx.Signal.RecommendedItemCount}) " +
                        "— type=switch is wrong, correct to card")),

                /* Priority 160: Rule 8 — not-found/timeout + modals + generic button
                 * not in form → LmslReRoute (fallback for buttons not caught by rule 1). */
                new HealRule("NotFoundWithModalAndGenericButton", 160,
                    ctx => ErrMatchesNotFound(ctx.LoweredError) &&
                           ctx.Signal.HasModal &&
                           IsGenericButtonAction(ctx.StepAction) &&
                           !ButtonInForm(ctx.Signal, ctx.StepAction),
                    ctx => Decide(ctx, HealStrategy.LmslReRoute,
                        "not-found/timeout + modals exist + generic button not in form — try modal route")),

                /* Priority 9999: Default fallback — no rule matched. */
                new HealRule("Default", 9999,
                    ctx => true,
                    ctx => Decide(ctx, HealStrategy.DefaultRetry, "no rule matched")),
            };

            /* Validate no duplicate priorities — programming error if detected. */
            var duplicatePriorities = rules
                .GroupBy(r => r.Priority)
                .Where(g => g.Count() > 1)
                .ToList();
            if (duplicatePriorities.Any())
            {
                var dupInfo = string.Join(", ",
                    duplicatePriorities.Select(g => $"priority {g.Key} ({string.Join("/", g.Select(r => r.Name))})"));
                throw new InvalidOperationException(
                    $"Duplicate HealRule priorities detected — {dupInfo}. " +
                    "Each rule must have a unique priority to guarantee deterministic ordering.");
            }

            return rules.OrderBy(r => r.Priority).ToList();
        }

        // ──────────────────────────────────────────────────────────────────
        //  Public API (backward-compatible overloads — unchanged signatures)
        // ──────────────────────────────────────────────────────────────────

        /// <summary>
        /// Classify failure root cause and return heal strategy (backward
        /// compatible overload, no IntentHint).
        /// </summary>
        public static HealStrategy Classify(HealSignal signal, string stepAction, string errorMsg)
            => Classify(signal, stepAction, errorMsg, intentHint: null);

        /// <summary>
        /// Classify failure root cause and return heal strategy (structured
        /// version, accepts IntentHint).
        /// P2-Update: prefers IntentHint.Context/TargetType for structural
        /// classification, falls back to errorMsg string matching.
        /// </summary>
        /// <param name="signal">DOM signal collected before the step (from prior verify or Step1 pre-collect)</param>
        /// <param name="stepAction">Current step action description (e.g. "Click Confirm button")</param>
        /// <param name="errorMsg">Failure error message</param>
        /// <param name="intentHint">Semantic intent from standardize phase (context/target_type/action etc.), may be null</param>
        public static HealStrategy Classify(HealSignal signal, string stepAction, string errorMsg, IntentHint intentHint)
        {
            return Classify(signal, stepAction, errorMsg, intentHint, caseContext: null);
        }

        /// <summary>
        /// P2+P3: Full Classify — accepts CaseExecutionContext, can check
        /// cascaded failure before all other rules. Cascaded failure has the
        /// highest priority: Step N fails but the root cause is Step N-1's
        /// navigation warning (URL unchanged) → retrying Step N is pointless →
        /// return FailFast to skip retry.
        /// internal because CaseExecutionContext is internal.
        /// </summary>
        /// <param name="caseContext">Current case execution context (LastNavWarningStepNo/UrlBefore/CurrentUrl), may be null</param>
        internal static HealStrategy Classify(HealSignal signal, string stepAction, string errorMsg,
            IntentHint intentHint, CaseExecutionContext caseContext)
        {
            var ctx = new HealContext(signal, stepAction, errorMsg, intentHint, caseContext);

            foreach (var rule in _rules)
            {
                if (rule.Predicate(ctx))
                {
                    return rule.Strategy(ctx);
                }
            }

            /* Unreachable: the "Default" rule (priority 9999) always matches.
             * Kept as a safety net in case the rule list is accidentally
             * modified to remove Default. */
            return HealStrategy.DefaultRetry;
        }

        // ──────────────────────────────────────────────────────────────────
        //  Rule introspection (for rule-order guard tests, Task 10/11)
        // ──────────────────────────────────────────────────────────────────

        /// <summary>
        /// Returns the rule list (ordered by priority). Internal because
        /// <see cref="HealRule"/> is internal; accessible from tests via
        /// InternalsVisibleTo.
        /// </summary>
        internal static IReadOnlyList<HealRule> GetRules() => _rules;

        /// <summary>
        /// Returns rule names in priority order. Useful for rule-order
        /// guard tests that assert the sequence is unchanged.
        /// </summary>
        internal static IReadOnlyList<string> GetRuleNames() => _rules.Select(r => r.Name).ToList();

        /// <summary>
        /// Returns rule priorities in order. Useful for asserting no
        /// duplicates and verifying relative ordering.
        /// </summary>
        internal static IReadOnlyList<int> GetRulePriorities() => _rules.Select(r => r.Priority).ToList();

        // ──────────────────────────────────────────────────────────────────
        //  Predicates & helpers
        // ──────────────────────────────────────────────────────────────────

        /// <summary>
        /// P3-B3: Determine if this is a cascaded failure.
        /// Condition: previous step had NVR warning (LastNavWarningStepNo.HasValue)
        ///            and current URL still equals the url_before recorded at
        ///            NVR time (meaning navigation did not succeed).
        /// </summary>
        private static bool IsCascadedFailure(CaseExecutionContext ctx)
        {
            return ctx.LastNavWarningStepNo.HasValue
                && !string.IsNullOrEmpty(ctx.LastNavWarningUrlBefore)
                && !string.IsNullOrEmpty(ctx.CurrentUrl)
                && string.Equals(ctx.CurrentUrl, ctx.LastNavWarningUrlBefore, StringComparison.OrdinalIgnoreCase);
        }

        private static string TruncateUrl(string url, int maxLen)
        {
            if (string.IsNullOrEmpty(url)) return "";
            return url.Length <= maxLen ? url : url.Substring(0, maxLen) + "...";
        }

        /// <summary>
        /// Returns true if target_type is "radio" or "checkbox" (case-insensitive).
        /// </summary>
        private static bool IsRadioOrCheckbox(string targetType)
        {
            string tt = (targetType ?? "").ToLowerInvariant();
            return tt == "radio" || tt == "checkbox";
        }

        /// <summary>
        /// Returns true if the action's target button is found in FormButtons
        /// (case-insensitive substring match).
        /// </summary>
        private static bool ButtonInForm(HealSignal signal, string action)
        {
            string targetButton = ExtractTargetButton(action);
            if (string.IsNullOrEmpty(targetButton)) return false;
            return signal.FormButtons.Any(b =>
                b.IndexOf(targetButton, StringComparison.OrdinalIgnoreCase) >= 0);
        }

        /// <summary>
        /// Error matches visibility/unsupported/tabs-container/timeout pattern
        /// (rule 1.5 condition). Input must be lowercased.
        /// </summary>
        private static bool ErrMatchesVisibility(string loweredErr)
        {
            return loweredErr.Contains("not visible") || loweredErr.Contains("not found")
                || loweredErr.Contains("unsupported") || loweredErr.Contains("tabs container")
                || loweredErr.Contains("timeout");
        }

        /// <summary>
        /// Error matches not-visible/not-found/timeout pattern (rule 8 condition).
        /// Input must be lowercased.
        /// </summary>
        private static bool ErrMatchesNotFound(string loweredErr)
        {
            return loweredErr.Contains("not visible") || loweredErr.Contains("not found")
                || loweredErr.Contains("timeout");
        }

        /// <summary>
        /// Error matches table-not-found pattern (rule 1.6 condition).
        /// Input must be lowercased.
        /// </summary>
        private static bool ErrMatchesTableNotFound(string loweredErr)
        {
            return loweredErr.Contains("no table found") || loweredErr.Contains("table container")
                || loweredErr.Contains("table not visible");
        }

        /// <summary>
        /// Case-insensitive check if any menu item contains the target text.
        /// </summary>
        private static bool MenuItemsContain(List<string> menuItems, string target)
        {
            return menuItems.Any(m =>
                m.IndexOf(target, StringComparison.OrdinalIgnoreCase) >= 0);
        }

        /// <summary>
        /// Log the decision and return the strategy. Centralizes the
        /// LogDecision + return pattern used by every rule.
        /// </summary>
        private static HealStrategy Decide(HealContext ctx, HealStrategy strategy, string reason)
        {
            LogDecision(ctx.Signal, ctx.StepAction, ctx.ErrorMsg, strategy, reason);
            return strategy;
        }

        /// <summary>
        /// Determine if the action is a generic button action (Confirm/Cancel/OK/Submit/Save/Delete).
        /// </summary>
        private static bool IsGenericButtonAction(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            string lower = action.ToLowerInvariant();
            return GenericButtonKeywords.Any(k => lower.Contains(k));
        }

        /// <summary>
        /// Determine if the action is any button action (not limited to generic buttons).
        /// Rule 1.5 uses this to exclude button actions — non-generic buttons
        /// (e.g. Refresh/Export) should not be treated as "non-button" by rule 1.5.
        /// </summary>
        private static bool IsButtonAction(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            string lower = action.ToLowerInvariant();
            return lower.Contains("button") || lower.Contains("按钮");
        }

        /// <summary>
        /// Extract the target button text from the step action.
        /// E.g. "Click Confirm button" → "Confirm"
        ///      "click the Save button" → "Save"
        /// </summary>
        private static string ExtractTargetButton(string action)
        {
            if (string.IsNullOrEmpty(action)) return "";
            foreach (var keyword in GenericButtonKeywords)
            {
                int idx = action.IndexOf(keyword, StringComparison.OrdinalIgnoreCase);
                if (idx >= 0)
                {
                    return keyword;
                }
            }
            return "";
        }

        /// <summary>
        /// Determine if the action is a navigation action.
        /// </summary>
        private static bool IsNavigateAction(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            string lower = action.ToLowerInvariant();
            return lower.Contains("navigate") || lower.Contains("菜单") ||
                   lower.Contains("menu") || lower.Contains("go to") ||
                   lower.Contains("跳转") || lower.Contains("打开");
        }

        /// <summary>
        /// Extract the target menu text from a navigation step.
        /// E.g. "navigate to RECRUITMENT,Jobs" → "Jobs"
        ///      "click 用户管理 menu" → "用户管理"
        /// </summary>
        private static string ExtractNavigateTarget(string action)
        {
            if (string.IsNullOrEmpty(action)) return "";
            string[] delimiters = { ",", "->", "→", ">", "/" };
            string target = action;
            foreach (var delim in delimiters)
            {
                int idx = target.LastIndexOf(delim, StringComparison.OrdinalIgnoreCase);
                if (idx >= 0 && idx + delim.Length < target.Length)
                {
                    target = target.Substring(idx + delim.Length);
                }
            }
            return target.Trim();
        }

        /// <summary>
        /// Determine if the action is a table action.
        /// </summary>
        private static bool IsTableAction(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            string lower = action.ToLowerInvariant();
            return lower.Contains("table_") || lower.Contains("表格") ||
                   lower.Contains("verify_table") || lower.Contains("table_cell");
        }

        /// <summary>
        /// Determine if the action is a select/dropdown action (e.g. "Select Languages").
        /// </summary>
        private static bool IsSelectAction(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            string lower = action.ToLowerInvariant();
            return lower.Contains("select") || lower.Contains("选择") ||
                   lower.Contains("下拉") || lower.Contains("dropdown");
        }

        /// <summary>
        /// Determine if the action is a form action (fill/input/check etc.).
        /// </summary>
        private static bool IsFormAction(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            string lower = action.ToLowerInvariant();
            return lower.Contains("fill") || lower.Contains("输入") ||
                   lower.Contains("勾选") || lower.Contains("check") ||
                   lower.Contains("upload") || lower.Contains("上传");
        }

        /// <summary>
        /// Determine if the action is a verify action (e.g. "verify X state").
        /// P1-Fix-Step14: verify + modal open means the target may be inside
        /// the modal; should not close modal via LmslReRoute but correct
        /// context=modal via CorrectType.
        /// </summary>
        private static bool IsVerifyAction(string action)
        {
            if (string.IsNullOrEmpty(action)) return false;
            string lower = action.ToLowerInvariant();
            return lower.Contains("verify") || lower.Contains("验证") ||
                   lower.Contains("确认状态") || lower.Contains("check state");
        }

        /// <summary>
        /// Unified log output (for debugging and telemetry).
        /// </summary>
        private static void LogDecision(HealSignal signal, string stepAction, string errorMsg,
            HealStrategy strategy, string reason)
        {
            string signalDiag = signal?.ToDiagString() ?? "null";
            string actionShort = string.IsNullOrEmpty(stepAction) ? "" :
                (stepAction.Length > 60 ? stepAction.Substring(0, 60) + "..." : stepAction);
            string errShort = string.IsNullOrEmpty(errorMsg) ? "" :
                (errorMsg.Length > 100 ? errorMsg.Substring(0, 100) + "..." : errorMsg);

            LogHelper.Info(
                $"[HealRouter] strategy={strategy} | reason={reason} | " +
                $"step='{actionShort}' | err='{errShort}' | signal=[{signalDiag}]");
        }
    }

    /// <summary>
    /// Heal strategy enum.
    /// </summary>
    public enum HealStrategy
    {
        /// <summary>AutoHeal script path: dropdown open / skeleton wait / spinner wait</summary>
        AutoHealScript,

        /// <summary>LMSL same-run re-route: modals exist + generic button → re-RouteViaLlmAsync</summary>
        LmslReRoute,

        /// <summary>Fallback: LLM regenerates script</summary>
        DefaultRetry,

        /// <summary>P1-CorrectType: type misidentification correction (e.g. checkbox→card)
        /// Scenario: standardize phase LLM misidentifies type=checkbox, but DOM is recommended-item card
        /// Strategy: fix intent_hint.target_type + re-RouteViaLlmAsync + regenerate script
        /// Difference from LmslReRoute: LmslReRoute changes context (form→modal), CorrectType changes target_type</summary>
        CorrectType,

        /// <summary>P3-FailFast: cascaded failure early-fail — Step N fails but root cause is Step N-1's nav warning
        /// (URL unchanged), retrying Step N won't succeed, so mark as failed immediately to avoid wasted retries.
        /// Typical scenario: Step5 click didn't navigate (URL unchanged), Step6 verify_table inevitably fails,
        /// retrying Step6 won't succeed (page didn't change).
        /// Trigger: _caseContext.LastNavWarningStepNo.HasValue &&
        ///          gapPageUrl == _caseContext.LastNavWarningUrlBefore
        /// Returned by HealRouter when cascaded failure is detected.</summary>
        FailFast
    }
}
