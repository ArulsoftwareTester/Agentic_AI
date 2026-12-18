using System;
using System.Collections.Generic;
using System.Linq;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Cross-step variable state helpers extracted from OrchestratorStepExecutor
    /// (Wave 3 Task 9 incremental progress).
    ///
    /// These two methods are pure functions of (caseContext, step, arguments) —
    /// they never mutate <see cref="CaseExecutionContext"/>. They were lifted
    /// verbatim from OrchestratorStepExecutor.cs to reduce its surface area
    /// (7086 → target &lt; 1500). Behavior is preserved exactly.
    ///
    /// Why a static helper and not an IStepPhaseHandler:
    ///   The cross-step variable lifecycle (capture during step execution +
    ///   inject during verify intent build) is interleaved with the main
    ///   ExecuteSingleStepAsync loop and cannot be cleanly isolated as a
    ///   sequential phase without restructuring the 3000-line execution path.
    ///   That larger refactor is tracked as Wave 3 follow-up. For now, these
    ///   stateless helpers give us a clear extraction boundary and a natural
    ///   home for future cross-step logic.
    ///
    /// Spec: arch-debt-paydown-from-phase4-audit Wave 3 Task 9.
    /// Original code: OrchestratorStepExecutor.cs L1337-1443 (InjectRowMatchValuesForDelete)
    ///   and L6382-6421 (BuildStepVariablesJsonForVerify).
    /// </summary>
    internal static class CrossStepStateCoordinator
    {
        /// <summary>
        /// Build the step_variables JSON payload passed to the verify MCP tool.
        ///
        /// Values stored in <see cref="CaseExecutionContext.StepVariables"/> may be
        /// plain strings or JSON-encoded objects/arrays (e.g., table snapshots).
        /// This method re-parses JSON-looking values so nested structures reach
        /// verify_runtime as dicts/lists, not escaped strings.
        ///
        /// Returns "{}" when no variables are captured (prevents null crashes
        /// on the Python side).
        /// </summary>
        public static string BuildStepVariablesJsonForVerify(CaseExecutionContext caseContext)
        {
            if (caseContext?.StepVariables == null || caseContext.StepVariables.Count == 0)
            {
                return "{}";
            }

            var jobj = new JObject();
            foreach (var kv in caseContext.StepVariables)
            {
                if (string.IsNullOrEmpty(kv.Key)) continue;
                var value = kv.Value ?? "";
                if (string.IsNullOrEmpty(value))
                {
                    jobj[kv.Key] = "";
                    continue;
                }
                /* Try parse value as JSON; if it succeeds and yields an object/array,
                 * embed as nested structure (so snapshot dict reaches verify_runtime
                 * as a dict, not a string). Otherwise store as plain string. */
                JToken parsed = null;
                try
                {
                    parsed = JToken.Parse(value);
                }
                catch (Exception)
                {
                    parsed = null;
                }
                if (parsed != null && (parsed.Type == JTokenType.Object || parsed.Type == JTokenType.Array))
                {
                    jobj[kv.Key] = parsed;
                }
                else
                {
                    jobj[kv.Key] = value;
                }
            }
            return jobj.ToString(Formatting.None);
        }

        /// <summary>
        /// P-DeleteRowAutoLink: Auto-inject StepVariables (step_N values) as
        /// semantic_locator.row_match_values for delete-row actions.
        ///
        /// Uses caseContext.StepVariableActions to determine action type per step.
        /// Only input-class actions (fill/select/input/enter/choose/type/set) are
        /// injected — non-input actions (click/verify/navigate/...) produce noise
        /// values (toast text, status descriptions) that would mismatch table rows.
        ///
        /// Detection rules for "delete-row action" (ordered by specificity):
        ///   1. StartsWith("delete")/("remove") → delete-row action
        ///      e.g., "Delete the newly created combination"
        ///   2. Contains("delete") OR Contains("remove") AND action length > 25 chars
        ///      → combined delete action (user merged confirm into one step)
        ///      e.g., "Click 'Delete' button to delete the newly created combination"
        ///      (the "to delete ... <object>" tail distinguishes from pure confirm)
        ///   3. Pure "Click 'Delete' button" (short, no object) → dialog confirm
        ///      Injecting row_match_values for the confirmation button causes the
        ///      template to search the table (which is obscured by the dialog) →
        ///      click timeout → step failure.
        /// </summary>
        public static void InjectRowMatchValuesForDelete(
            CaseExecutionContext caseContext,
            Dictionary<string, object> arguments,
            TestStep step)
        {
            try
            {
                if (arguments == null || !arguments.ContainsKey("intent") || step == null) return;
                if (caseContext?.StepVariables == null || caseContext.StepVariables.Count == 0) return;

                var actionLower = (step.Action ?? "").ToLowerInvariant().Trim();
                /* P-Fix-DialogConfirm: Inject row_match_values ONLY when the step is a
                 * delete-row action, NOT a dialog confirmation click. */
                bool isDeleteRowAction;
                if (actionLower.StartsWith("delete") || actionLower.StartsWith("remove"))
                {
                    isDeleteRowAction = true;
                }
                else if ((actionLower.Contains("delete") || actionLower.Contains("remove"))
                         && actionLower.Length > 25)
                {
                    // Combined action: "Click 'Delete' button to delete the newly created combination"
                    // The length threshold (25) distinguishes from pure "Click 'Delete' button"
                    // (21 chars). Combined actions describe the delete target, not just confirm.
                    isDeleteRowAction = true;
                }
                else
                {
                    isDeleteRowAction = false;
                }
                if (!isDeleteRowAction) return;

                var intentStr = arguments["intent"]?.ToString();
                if (string.IsNullOrEmpty(intentStr)) return;

                var currentStepKey = "step_" + step.StepNo;
                /* P-StepVarActionMeta: input-class actions are row identifiers (e.g., AD1, test, 100).
                 * Non-input actions (click/verify/navigate/wait/scroll/hover/blur/focus/note/remember)
                 * produce noise values (toast text, status descriptions) that should be excluded. */
                var inputActions = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
                {
                    "fill", "select", "input", "enter", "choose", "type", "set"
                };
                var stepValues = new List<string>();
                var hasActionMeta = caseContext.StepVariableActions != null
                    && caseContext.StepVariableActions.Count > 0;
                foreach (var kv in caseContext.StepVariables)
                {
                    if (kv.Key == null || kv.Key == currentStepKey) continue;
                    if (!kv.Key.StartsWith("step_")) continue;
                    if (string.IsNullOrWhiteSpace(kv.Value)) continue;
                    if (kv.Value == "true" || kv.Value == "false") continue;

                    /* P-StepVarActionMeta: when action metadata is available, only accept
                     * input-class actions. If metadata is missing (old data / non-step_N key),
                     * fall back to accepting the value (backward compatible). */
                    if (hasActionMeta
                        && caseContext.StepVariableActions.TryGetValue(kv.Key, out var actType)
                        && !inputActions.Contains(actType))
                    {
                        LogHelper.Info(
                            $"[LLMRowMatch-Inject] Skipping non-input step value: " +
                            $"{kv.Key}='{kv.Value}' (action={actType}, not input-class)");
                        continue;
                    }

                    if (!stepValues.Contains(kv.Value))
                        stepValues.Add(kv.Value);
                }
                if (stepValues.Count == 0) return;

                var intent = JObject.Parse(intentStr);
                var target = intent["target"] as JObject;
                if (target == null)
                {
                    target = new JObject();
                    intent["target"] = target;
                }
                var sem = target["semantic_locator"] as JObject;
                if (sem == null)
                {
                    sem = new JObject();
                    target["semantic_locator"] = sem;
                }
                sem["row_match_values"] = new JArray(stepValues);

                arguments["intent"] = intent.ToString(Formatting.None);
                LogHelper.Info(
                    $"[LLMRowMatch-Inject] Injected row_match_values=[{string.Join(", ", stepValues)}] " +
                    $"from input-class StepVariables for delete step | stepAction=\"{step.Action}\"" +
                    (hasActionMeta ? " (filtered by action type)" : " (no action meta, used all)"));
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[LLMRowMatch-Inject] Failed to inject row_match_values: {ex.Message}");
            }
        }
    }
}
