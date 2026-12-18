using System;
using System.Collections.Generic;
using System.Text.RegularExpressions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Builds universal VerifyIntent JSON from TestStep + IntentHint for VerifyEngine MCP tool.
    /// </summary>
    internal static class VerifyIntentBuilder
    {
        /// <summary>
        /// Build VerifyIntent JSON. Returns null when step is not a verification step.
        /// P-Fix-ExpectedRef: Resolves {{var}} / {{step_N}} placeholders in assertion.expected
        /// and target.value from StepVariables (cross-step value references).
        /// Example: Step 2 captures "E2E" → step_2="E2E". Step 5 verify has
        /// assertion.expected="{{step_2}}" → resolved to "E2E" before sending to VerifyEngine.
        /// </summary>
        public static string Build(TestStep step, string intentHintJson = null,
            Dictionary<string, string> stepVariables = null,
            Dictionary<string, string> stepVariableActions = null,
            Dictionary<string, string> stepVariableLabels = null)
        {
            if (step == null)
                return null;

            // Form checkbox/radio operations must not enter VerifyEngine.
            if (StepActionSemantics.IsFormControlSelection(step.Action))
                return null;

            if (!OrchestratorStepExecutor.IsReadOnlyStep(step.Action, step.Expectation))
                return null;

            var hint = !string.IsNullOrWhiteSpace(intentHintJson)
                ? IntentHintParser.Parse(intentHintJson)
                : step.ParsedIntentHint;

            var verifyText = ResolveVerifyText(step.Action, step.Expectation);
            var expLower = verifyText.ToLowerInvariant();

            var jo = new JObject
            {
                ["action"] = "verify",
                ["expectation"] = verifyText,
                ["highlight"] = true
            };

            var target = new JObject();
            var sem = new JObject();

            if (hint != null)
            {
                if (!string.IsNullOrEmpty(hint.Context))
                    sem["context"] = hint.Context;
                if (!string.IsNullOrEmpty(hint.Label))
                    sem["label"] = hint.Label;
                if (!string.IsNullOrEmpty(hint.Column))
                    sem["column"] = hint.Column;
                if (!string.IsNullOrEmpty(hint.Row))
                    sem["row"] = hint.Row;
                if (!string.IsNullOrEmpty(hint.TargetType))
                    target["type"] = hint.TargetType;
                if (!string.IsNullOrEmpty(hint.Value))
                {
                    target["value"] = hint.Value;
                    jo["value"] = hint.Value;
                }
                if (hint.Expected.HasValue)
                {
                    jo["expected"] = hint.Expected.Value;
                    target["expected"] = hint.Expected.Value;
                }
                // P-StateChanged: emit ref_step so VerifyEngine can resolve the
                // prior step's element snapshot (StepVariables[step_N_snapshot])
                // instead of re-locating the element by label/text.
                if (hint.RefStep.HasValue)
                    target["ref_step"] = hint.RefStep.Value;

                // P-Fix-ContainerAnchorForward: forward container_anchor so verify_runtime.py.tpl
                // can disambiguate multi-table pages (e.g., centrifuge_pricing has Adjustors +
                // Service Details tables on the same page). Without this, _locate_table returns
                // the FIRST table on the page, causing verify to scan the wrong table.
                //
                // Also normalize PascalCase sub-fields (Heading/Container_type) to camelCase
                // (heading/container_type) so verify_runtime's `_container_anchor.get("heading")`
                // works regardless of whether the source is TestCaseEntity (PascalCase, Run
                // Standard mode) or LLM-standardized (camelCase, Run From Start mode).
                //
                // Evidence: runGuid=ea9ef6cd Step7 — IntentHintParser correctly extracted
                // container_anchor={"Heading":"Service Details","Container_type":"container"}
                // but VerifyIntentBuilder dropped it → MCP received intent without
                // container_anchor → _container_heading was empty → _locate_table fell back
                // to first table (Adjustors, 11 rows) instead of Service Details.
                if (!string.IsNullOrEmpty(hint.ContainerAnchor))
                {
                    try
                    {
                        var anchorObj = JObject.Parse(hint.ContainerAnchor);
                        // Normalize sub-field keys to camelCase (Heading→heading,
                        // Container_type→container_type). This mirrors the Python-side
                        // normalization in verify_intent.py (P-Fix-AnchorCase), but doing
                        // it here ensures the JSON sent to MCP is already correct.
                        var normalized = new JObject();
                        foreach (var prop in anchorObj.Properties())
                        {
                            var key = prop.Name;
                            // Convert first char to lowercase if it's uppercase
                            if (!string.IsNullOrEmpty(key) && char.IsUpper(key[0]))
                            {
                                key = char.ToLowerInvariant(key[0]) + (key.Length > 1 ? key.Substring(1) : "");
                            }
                            normalized[key] = prop.Value;
                        }
                        sem["container_anchor"] = normalized;
                    }
                    catch
                    {
                        // ContainerAnchor is not valid JSON; store as-is (defensive)
                        sem["container_anchor"] = hint.ContainerAnchor;
                    }
                }
            }

            // P-Fix-ContextOrder: infer context BEFORE ApplyTableVerifySemanticSchema.
            // When IntentHint is ABSENT (hint=null), sem["context"] is null. The old
            // order placed this block AFTER ApplyTableVerifySemanticSchema, so the
            // table-verify schema check (context == "table") failed early and column
            // was never extracted → VerifyEngine received column="" → "Cell not found:
            // column=". Moving context inference before the schema apply ensures
            // verifyText keywords (表格/列/首行) populate context="table" first.
            if (sem["context"] == null)
            {
                // P-Fix-CJKContext: context 推断必须同时支持中英文关键词
                if (expLower.Contains("table") || expLower.Contains("column") || expLower.Contains("row")
                    || expLower.Contains("表格") || expLower.Contains("列") || expLower.Contains("行"))
                    sem["context"] = "table";
                else if (expLower.Contains("form") || expLower.Contains("field") || expLower.Contains("input")
                    || expLower.Contains("表单") || expLower.Contains("输入") || expLower.Contains("字段"))
                    sem["context"] = "form";
                else if (expLower.Contains("dialog") || expLower.Contains("modal") || expLower.Contains("popup")
                    || expLower.Contains("弹窗") || expLower.Contains("窗口") || expLower.Contains("对话框"))
                    sem["context"] = "modal";
                else
                    sem["context"] = "page";
            }

            ApplyTableVerifySemanticSchema(sem, target, hint, verifyText);

            if (sem["label"] == null)
            {
                var quoted = ExtractQuoted(verifyText);
                if (!string.IsNullOrEmpty(quoted))
                    sem["label"] = quoted;
            }

            target["semantic_locator"] = sem;

            if (!string.IsNullOrWhiteSpace(intentHintJson))
            {
                try
                {
                    var rawHint = JObject.Parse(intentHintJson);
                    // P-StateChanged: assertion block (including the new
                    // "attribute" field for state_changed assertions) is passed
                    // through verbatim as raw JSON. The LLM emits:
                    //   {"assertion": {"type": "state_changed", "attribute": "checked"}}
                    // and the entire object flows to VerifyEngine unchanged.
                    // No explicit field mapping needed for "attribute" — it
                    // auto-deserializes via this passthrough.
                    if (rawHint["assertion"] is JObject assertion)
                        jo["assertion"] = assertion;
                    if (rawHint["verify_type"] != null)
                        target["verify_type"] = rawHint["verify_type"];
                    if (rawHint["check_type"] != null)
                        target["check_type"] = rawHint["check_type"];
                    // P-StateChanged: fallback when hint is null (e.g. IntentHintParser
                    // failed but raw JSON is valid). Read ref_step from top-level
                    // OR nested target.ref_step, mirroring IntentHintParser logic.
                    if (target["ref_step"] == null)
                    {
                        var refStepToken = rawHint["ref_step"] ?? rawHint["target"]?["ref_step"];
                        if (refStepToken != null)
                            target["ref_step"] = refStepToken;
                    }
                }
                catch
                {
                    // ignore malformed hint
                }
            }

            if (expLower.Contains("placeholder") || expLower.Contains("水印") || expLower.Contains("watermark") || expLower.Contains("占位"))
            {
                if (jo["assertion"] == null)
                    jo["assertion"] = new JObject { ["type"] = "placeholder" };
                if (target["type"] == null)
                    target["type"] = "input";
            }

            if ((expLower.Contains("dropdown") || expLower.Contains("下拉"))
                && (expLower.Contains("present") || expLower.Contains("displayed") || expLower.Contains("exists")
                    || expLower.Contains("存在") || expLower.Contains("显示") || expLower.Contains("可见")))
            {
                if (jo["assertion"] == null)
                    jo["assertion"] = new JObject { ["type"] = "visible", ["operator"] = "equals", ["expected"] = true };
                if (target["type"] == null)
                    target["type"] = "dropdown";
            }

            /* P-Fix-TableCellVsHeader: "验证表格第一行'X'列是'Y'" is a CELL verification
             * (checking data in first row), NOT a header verification. The old code
             * triggered table_header for ANY text containing "表格"+"列", which caused
             * the verify engine to check the header row instead of the data row.
             * Fix: exclude row-reference patterns (第一行/首行/first row) from table_header,
             * and set table_cell assertion for those cases instead. */
            bool hasRowRef = expLower.Contains("第一行") || expLower.Contains("首行")
                || expLower.Contains("first row") || expLower.Contains("first data row");
            if (!hasRowRef
                && (expLower.Contains("columns") || (expLower.Contains("column") && expLower.Contains("table"))
                    || (expLower.Contains("列") && expLower.Contains("表格"))))
            {
                var allQuoted = ExtractAllQuoted(verifyText);
                if (allQuoted.Count > 0)
                {
                    jo["assertion"] = new JObject
                    {
                        ["type"] = "table_header",
                        ["operator"] = "contains_all",
                        ["expected"] = string.Join(", ", allQuoted)
                    };
                    sem["context"] = "table";
                    target["type"] = "table";
                }
            }

            /* P-Fix-TableCellVsHeader: When row reference is present (第一行/首行/first row),
             * set table_cell assertion to verify the cell DATA, not the header.
             * ApplyTableVerifySemanticSchema already set column/row, but we still need
             * to set the assertion type and expected value. */
            if (hasRowRef && jo["assertion"] == null
                && (expLower.Contains("列") || expLower.Contains("column")))
            {
                var allQuoted = ExtractAllQuoted(verifyText);
                string cellExpected = allQuoted.Count > 0 ? allQuoted[allQuoted.Count - 1] : "";
                bool isNegated = expLower.Contains("不包含") || expLower.Contains("not contain");
                jo["assertion"] = new JObject
                {
                    ["type"] = "table_cell",
                    ["operator"] = isNegated ? "not_contains" : "contains",
                    ["expected"] = cellExpected
                };
                if (!isNegated) jo["expected"] = true;
                sem["context"] = "table";
                target["type"] = "cell";
            }

            // P-Fix-CJKKeywords: "multiple entries/rows/listed" 中英文双语支持
            if ((expLower.Contains("multiple") && (expLower.Contains("entries") || expLower.Contains("rows") || expLower.Contains("listed")))
                || (expLower.Contains("多条") && (expLower.Contains("记录") || expLower.Contains("数据") || expLower.Contains("行")))
                || expLower.Contains("多行") || expLower.Contains("多条记录"))
            {
                jo["assertion"] = new JObject
                {
                    ["type"] = "row_count",
                    ["operator"] = "gte",
                    ["expected"] = 2
                };
                sem["context"] = "table";
                target["type"] = "table";
            }

            if (StepActionSemantics.IsWaitAction(step.Action)
                && string.Equals(sem["context"]?.ToString(), "table", StringComparison.OrdinalIgnoreCase))
            {
                // P0-A1: wait_until assertion — poll until table cell text matches expected value.
                // Routed when action starts with 等待/wait AND context is table.
                // Uses page.wait_for_function (Playwright native polling) in verify_runtime.py.tpl.
                var waitExpected = ExtractWaitExpectedText(verifyText) ?? ExtractQuoted(verifyText) ?? "";
                jo["assertion"] = new JObject
                {
                    ["type"] = "wait_until",
                    ["operator"] = "contains",
                    ["expected"] = waitExpected,
                    ["timeout_seconds"] = 30
                };
                if (target["type"] == null)
                    target["type"] = "cell";
                LogHelper.Info($"[VerifyIntentBuilder] wait_until detected: action='{step.Action}', column='{sem["column"]}', expected='{waitExpected}'");
            }
            else if (expLower.Contains("visually distinct") || expLower.Contains("distinct from each other")
                || expLower.Contains("视觉上区分") || expLower.Contains("视觉上不同") || expLower.Contains("颜色不同")
                || expLower.Contains("颜色区分") || expLower.Contains("相互区分"))
            {
                var distinctQuoted = ExtractAllQuoted(verifyText);
                var pair = distinctQuoted.Count >= 2
                    ? string.Join(", ", distinctQuoted.GetRange(0, 2))
                    : "Active, Inactive";
                jo["assertion"] = new JObject
                {
                    ["type"] = "color_distinct",
                    ["operator"] = "distinct",
                    ["expected"] = pair
                };
                if (target["type"] == null)
                    target["type"] = "badge";
            }
            else if (IsDatetimeRangeVerification(expLower, verifyText))
            {
                LogHelper.Info($"[VerifyIntentBuilder] datetime_range detected: verifyText='{verifyText}', expLower='{expLower}'");
                ApplyDatetimeRangeAssertion(jo, target, sem, verifyText, expLower, hint);
            }
            else if (IsBadgeColorVerification(expLower, hint))
            {
                ApplyBadgeColorAssertion(jo, target, sem, verifyText, expLower, hint);
            }

            target["semantic_locator"] = sem;
            jo["target"] = target;
            if (jo["step_action"] == null && !string.IsNullOrWhiteSpace(step.Action))
                jo["step_action"] = step.Action;

            SyncResolvedValueFromAssertion(jo, target);

            /* P-Fix-ExpectedRef: Resolve {{var}} / {{step_N}} placeholders in assertion.expected
             * and target.value from StepVariables (cross-step value references).
             * Example: Step 2 captures "E2E" → step_2="E2E". Step 5 verify has
             * assertion.expected="{{step_2}}" → resolved to "E2E" before sending to VerifyEngine.
             * This enables verifying values captured by prior steps without hardcoding. */
            if (stepVariables != null && stepVariables.Count > 0)
            {
                ResolveVariableReferences(jo, "expected", stepVariables);
                ResolveVariableReferences(jo, "value", stepVariables);
                ResolveVariableReferences(target, "expected", stepVariables);
                ResolveVariableReferences(target, "value", stepVariables);
                if (jo["assertion"] is JObject assertionObj)
                {
                    ResolveVariableReferences(assertionObj, "expected", stepVariables);
                    ResolveVariableReferences(assertionObj, "start", stepVariables);
                    ResolveVariableReferences(assertionObj, "end", stepVariables);
                }

                /* P-CrossStepAutoLink: When verify action is "appears"/"contains" + table context,
                 * auto-inject all captured step values as expected_values array.
                 * This enables cross-step verification WITHOUT requiring users to write {{step_N}}.
                 * Example: Step 4-6 create a combo (AD1/test/100). Step 10 "Verify new combination
                 * appears in table" → auto-inject expected_values=["AD1","test","100"] →
                 * VerifyEngine checks the new row contains all these values.
                 * The actual result will show cross_step_matches for each value. */
                InjectCrossStepValues(jo, sem, verifyText, stepVariables, stepVariableActions, stepVariableLabels);
            }

            return jo.ToString(Formatting.None);
        }

        /// <summary>
        /// P-CrossStepAutoLink: Auto-inject StepVariables as expected_values when verify action
        /// is "appears"/"contains" + table context. This enables cross-step verification without
        /// requiring users to write {{step_N}} syntax — the system auto-associates prior step
        /// values with the current verify.
        /// Trigger conditions:
        ///   1. verifyText contains "appears" or "contains" (case-insensitive)
        ///   2. context is "table" (or verifyText mentions table)
        ///   3. StepVariables has at least 1 value from prior steps (step_N pattern)
        /// Behavior:
        ///   - Collects all step_N values from StepVariables
        ///   - Injects as assertion.expected_values array
        ///   - VerifyEngine (MCP) checks table row contains all these values
        ///   - actual result includes cross_step_matches showing which values matched
        /// </summary>
        private static void InjectCrossStepValues(JObject jo, JObject sem, string verifyText,
            Dictionary<string, string> stepVariables,
            Dictionary<string, string> stepVariableActions,
            Dictionary<string, string> stepVariableLabels = null)
        {
            if (stepVariables == null || stepVariables.Count == 0) return;

            var expLower = verifyText.ToLowerInvariant();

            /* Trigger condition 1: verifyText indicates existence/presence verification.
             * P-Fix-ExistsTrigger (2026-07-17): Extended trigger keywords to cover
             * "Verify the existence of the newly created data" pattern (runGuid=93392c84 Step7).
             * Original list missed "exists"/"existence"/"newly created"/"newly added"/"new record",
             * causing CrossStepAutoLink to be skipped → verify engine fell back to text-search
             * with literal value "test" → DOM has "'test' 644989" (variable-expanded) → MISS.
             * With these triggers, CrossStepAutoLink injects expected_values=['test 644989', 'RLHF']
             * → row_filter_match checks table row contains all prior step values. */
            bool isAppearsVerify = expLower.Contains("appears") || expLower.Contains("contains")
                || expLower.Contains("displayed") || expLower.Contains("shown")
                || expLower.Contains("exists") || expLower.Contains("existence")
                || expLower.Contains("newly created") || expLower.Contains("newly added")
                || expLower.Contains("new record") || expLower.Contains("just created")
                || expLower.Contains("出现在") || expLower.Contains("新增的")
                || expLower.Contains("新建的") || expLower.Contains("是否存在");
            if (!isAppearsVerify) return;

            /* Trigger condition 2: context is table OR verifyText mentions table */
            var context = sem["context"]?.ToString();
            bool isTableContext = "table".Equals(context, StringComparison.OrdinalIgnoreCase)
                || expLower.Contains("table") || expLower.Contains("combinations")
                || expLower.Contains("row") || expLower.Contains("entry") || expLower.Contains("record");
            if (!isTableContext) return;

            /* P-Fix-InputClassOnly (2026-07-17): Only collect values from INPUT-CLASS steps
             * (fill/select/input/enter/choose/type/set). This excludes noise from verify steps
             * (captured status like "(no toast system, no error — assumed success)") and
             * click steps (toast text), which can never be meaningful table-row filter tokens.
             * Mirrors LLMRowMatch-Inject (InjectRowMatchValuesForDelete) logic in
             * OrchestratorStepExecutor for consistency.
             * Evidence: runGuid=5271d8b8 Step10 — expected_values contained
             * "(no toast system, no error — assumed success)" from verify Step9 →
             * row_filter_match couldn't match any table row (contains_all requires ALL tokens
             * present, but the placeholder sentence never appears in a table row) → false failure.
             * Fallback: when stepVariableActions is empty (old data without action metadata),
             * fall back to accepting all step_N values (backward compatible, same as
             * LLMRowMatch-Inject's hasActionMeta fallback). */
            var inputActions = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            {
                "fill", "select", "input", "enter", "choose", "type", "set"
            };
            var hasActionMeta = stepVariableActions != null && stepVariableActions.Count > 0;

            /* P-Fix-SameLabelLastWins (2026-07-23): When the same input field is filled multiple times
             * (e.g., Step7 fill 99, Step8 fill 101 on "Base Max Transactions/Hour"), only the LAST
             * value should be kept as an expected_value. HTML input semantics: later fill overwrites
             * earlier value in the input box — UI displays only the last value.
             * Evidence: runGuid=2c7e87d6 Step12 — expected_values=[50, Data Collection, 99, 101, test1aa]
             * but row_text="test1aa 50% 0x multiplier 101 data collection inactive" (99 was overwritten
             * by 101 in the same input box) → filter mismatch on "99" → verify failed.
             * Fix: build label->last_step_N map (by step number), skip step_N whose label has a later
             * step_N. Only applies when label metadata is available; unlabeled steps keep original behavior. */
            var labelToLastStepNum = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            if (stepVariableLabels != null && stepVariableLabels.Count > 0)
            {
                foreach (var kv in stepVariables)
                {
                    if (kv.Key == null || !kv.Key.StartsWith("step_")) continue;
                    if (kv.Key.EndsWith("_snapshot", StringComparison.Ordinal)) continue;
                    if (!stepVariableLabels.TryGetValue(kv.Key, out var lbl) || string.IsNullOrEmpty(lbl)) continue;
                    if (int.TryParse(kv.Key.Substring(5), out var sn))
                    {
                        if (!labelToLastStepNum.TryGetValue(lbl, out var existing) || sn > existing)
                        {
                            labelToLastStepNum[lbl] = sn;
                        }
                    }
                }
            }
            bool IsLastForLabel(string stepKey)
            {
                if (stepVariableLabels == null || stepVariableLabels.Count == 0) return true;
                if (!stepVariableLabels.TryGetValue(stepKey, out var lbl) || string.IsNullOrEmpty(lbl)) return true;
                if (!labelToLastStepNum.TryGetValue(lbl, out var lastSn)) return true;
                if (!int.TryParse(stepKey.Substring(5), out var curSn)) return true;
                return curSn == lastSn;
            }

            /* Collect step_N values (exclude current step's own value, which is step_N where N=current stepNo).
             * We only want values from PRIOR steps. Since we don't know current stepNo here,
             * we include all step_N values — the current step's value won't be set yet anyway
             * (it gets set AFTER execution in UpdateOnStepPassed). */
            var stepValues = new List<string>();
            foreach (var kv in stepVariables)
            {
                if (kv.Key == null) continue;
                /* Only collect step_N pattern keys (not named vars like "last_selected") */
                if (!kv.Key.StartsWith("step_")) continue;
                /* P-Fix-SnapshotExclusion (2026-07-17): Skip step_N_snapshot keys.
                 * StepVariables stores both scalar values (step_4 = "'test' 274178")
                 * and snapshot objects (step_4_snapshot = '{"before":{...},"after":{...}}').
                 * Without this filter, snapshot JSON gets injected as a filter token,
                 * which can never match any table row text → false failure.
                 * Evidence: runGuid=4026c4b4 Step7 expected_values contained 3 snapshot
                 * JSON objects + 2 scalar values; row_filter_match couldn't match. */
                if (kv.Key.EndsWith("_snapshot", StringComparison.Ordinal)) continue;
                if (string.IsNullOrWhiteSpace(kv.Value)) continue;
                /* Skip boolean/empty values */
                if (kv.Value == "true" || kv.Value == "false") continue;
                /* P-Fix-SnapshotJsonGuard: Skip values that look like JSON objects/arrays.
                 * Defensive guard — if a non-snapshot key somehow contains a JSON
                 * object/array string (starts with '{' or '['), it cannot be a valid
                 * table-row filter token and would cause spurious filter mismatch. */
                var trimmedVal = kv.Value.TrimStart();
                if (trimmedVal.StartsWith("{", StringComparison.Ordinal)
                    || trimmedVal.StartsWith("[", StringComparison.Ordinal))
                    continue;
                /* P-Fix-InputClassOnly: when action metadata is available, only accept
                 * input-class actions (fill/select/input/enter/choose/type/set). Non-input
                 * actions (click/verify/navigate/wait/scroll/hover/blur/focus/note/remember)
                 * produce noise values (toast text, status placeholders) that should be
                 * excluded. Falls back to accepting the value when metadata is missing
                 * (backward compatible with old data). */
                if (hasActionMeta
                    && stepVariableActions.TryGetValue(kv.Key, out var actType)
                    && !string.IsNullOrEmpty(actType) // P-Fix-LockVarAction: empty action = no metadata, accept value (fallback)
                    && !inputActions.Contains(actType))
                {
                    LogHelper.Info(
                        $"[VerifyIntentBuilder-CrossStepAutoLink] Skipping non-input step value: " +
                        $"{kv.Key}='{kv.Value}' (action={actType}, not input-class)");
                    continue;
                }
                /* P-Fix-SearchNoiseFilter: Exclude search/filter-class fill steps from
                 * expected_values collection. Search inputs (label contains "search"/
                 * "filter"/"find") are not record-field values — they are used to filter
                 * the table BEFORE creating a record, so their values never appear in the
                 * newly created row. Including them causes false filter mismatch.
                 * Evidence: runGuid=f2ceacff Step12 — Step3 "fill 'test' into 'search'
                 * input" polluted expected_values with "test" → VerifyEngine checked
                 * new row contains "test" (it doesn't, it contains "test1aa") →
                 * "Filter mismatch: 1 of 1 rows do not match filter criteria".
                 * Fix: skip step_N values whose label matches search/filter pattern. */
                if (stepVariableLabels != null
                    && stepVariableLabels.TryGetValue(kv.Key, out var stepLabel)
                    && !string.IsNullOrEmpty(stepLabel))
                {
                    var labelLower = stepLabel.ToLowerInvariant();
                    if (labelLower.Contains("search") || labelLower.Contains("filter")
                        || labelLower.Contains("find") || labelLower.Contains("query"))
                    {
                        LogHelper.Info(
                            $"[VerifyIntentBuilder-CrossStepAutoLink] Skipping search-class step value: " +
                            $"{kv.Key}='{kv.Value}' (label='{stepLabel}', matches search/filter pattern)");
                        continue;
                    }
                }
                /* P-Fix-SameLabelLastWins: skip step_N whose label was filled again in a later
                 * step — only the last value reflects the actual UI state (HTML input overwrite
                 * semantics). Without this, both 99 and 101 enter expected_values but the row
                 * only shows 101 → false filter mismatch on "99". */
                if (!IsLastForLabel(kv.Key))
                {
                    LogHelper.Info(
                        $"[VerifyIntentBuilder-CrossStepAutoLink] Skipping overwritten step value: " +
                        $"{kv.Key}='{kv.Value}' (same label filled again in a later step, " +
                        "only last value kept per HTML input overwrite semantics)");
                    continue;
                }
                if (!stepValues.Contains(kv.Value))
                    stepValues.Add(kv.Value);
            }

            if (stepValues.Count == 0) return;

            /* Inject expected_values into assertion */
            var assertion = jo["assertion"] as JObject;
            if (assertion == null)
            {
                assertion = new JObject();
                jo["assertion"] = assertion;
            }
            assertion["expected_values"] = new JArray(stepValues);

            /* Also set type to row_filter_match if not already set to something specific */
            var assertType = assertion["type"]?.ToString();
            if (string.IsNullOrEmpty(assertType) || assertType == "text")
            {
                assertion["type"] = "row_filter_match";
                assertion["operator"] = "contains_all";
            }

            LogHelper.Info(
                $"[VerifyIntentBuilder-CrossStepAutoLink] Auto-injected expected_values=[{string.Join(", ", stepValues)}] " +
                $"for verifyText='{verifyText}', context='{context}'. " +
                $"VerifyEngine will check table row contains all prior step values.");
        }

        /// <summary>
        /// P-Fix-ExpectedRef: Resolve {{var_name}} / {{step_N}} placeholders in a JObject field.
        /// If the field value contains {{...}}, replaces with the actual value from stepVariables.
        /// Unresolved placeholders are kept as-is for upstream diagnostic.
        /// Logs a warning when a referenced variable is not found.
        /// </summary>
        private static void ResolveVariableReferences(JObject obj, string fieldName,
            Dictionary<string, string> stepVariables)
        {
            if (obj == null || stepVariables == null || stepVariables.Count == 0) return;
            var token = obj[fieldName];
            if (token == null) return;

            var rawValue = token.Type == JTokenType.String
                ? token.Value<string>()
                : token.ToString();
            if (string.IsNullOrEmpty(rawValue) || !rawValue.Contains("{{")) return;

            var resolved = rawValue;
            var missingVars = new List<string>();
            foreach (var kv in stepVariables)
            {
                if (string.IsNullOrEmpty(kv.Key)) continue;
                var placeholder = "{{" + kv.Key + "}}";
                if (resolved.Contains(placeholder))
                {
                    resolved = resolved.Replace(placeholder, kv.Value ?? "");
                }
            }

            /* Detect any remaining {{var}} placeholders not in stepVariables */
            var remainingMatches = Regex.Matches(resolved, @"\{\{([^}]+)\}\}");
            foreach (Match m in remainingMatches)
            {
                missingVars.Add(m.Groups[1].Value);
            }
            if (missingVars.Count > 0)
            {
                LogHelper.Warn(
                    $"[VerifyIntentBuilder-ExpectedRef] Unresolved variable reference(s) " +
                    $"in field '{fieldName}': [{string.Join(", ", missingVars)}]. " +
                    $"Available StepVariables: [{string.Join(", ", stepVariables.Keys)}]. " +
                    "Verify may fail if expected value is not resolved.");
            }

            obj[fieldName] = resolved;
        }

        /// <summary>
        /// Extracts expected text from wait-action verifyText (e.g.,
        /// "等待表格首行'Import Status'列显示'Completed'" → "Completed").
        /// Matches text after "显示" (display), optionally quoted with ASCII or CJK quotes.
        /// </summary>
        private static string ExtractWaitExpectedText(string verifyText)
        {
            if (string.IsNullOrWhiteSpace(verifyText))
                return null;
            const string Q = @"['""‘’“”]";
            var m = Regex.Match(verifyText,
                @"显示\s*" + Q + @"?([^'""‘’“”\n]+?)" + Q + @"?\s*$",
                RegexOptions.IgnoreCase);
            if (m.Success)
                return m.Groups[1].Value.Trim();
            return null;
        }

        private static void SyncResolvedValueFromAssertion(JObject jo, JObject target)
        {
            if (jo["assertion"] is not JObject assertion)
                return;
            var assertType = assertion["type"]?.Value<string>() ?? "";
            if (assertType is not ("background_color" or "color" or "color_distinct"))
                return;
            var expected = assertion["expected"]?.ToString();
            if (string.IsNullOrWhiteSpace(expected))
                return;
            jo["value"] = expected;
            target["value"] = expected;
        }

        /// <summary>
        /// Badge/status color verify: Expectation text is source of truth; IntentHint.Value is fallback only.
        /// </summary>
        private static void ApplyBadgeColorAssertion(
            JObject jo, JObject target, JObject sem,
            string expectation, string expLower, IntentHint hint)
        {
            var colorToken = ExtractColorToken(expectation);
            if (string.IsNullOrEmpty(colorToken) && hint != null && !string.IsNullOrEmpty(hint.Value))
                colorToken = ExtractColorToken(hint.Value) ?? hint.Value.Trim().ToLowerInvariant();
            if (string.IsNullOrEmpty(colorToken))
                return;

            jo["assertion"] = new JObject
            {
                ["type"] = "background_color",
                ["property"] = "backgroundColor",
                ["operator"] = ImpliesAllMatchingBadges(expLower) ? "color_match_all" : "color_match",
                ["expected"] = colorToken
            };
            if (target["type"] == null)
                target["type"] = "badge";
            else if (string.Equals(hint?.TargetType, "badge", StringComparison.OrdinalIgnoreCase))
                target["type"] = "badge";

            var badgeLabel = ExtractBadgeLabel(expectation, colorToken);
            if (!string.IsNullOrEmpty(badgeLabel))
                sem["label"] = badgeLabel;
            else if (hint != null && !string.IsNullOrEmpty(hint.Label))
                sem["label"] = hint.Label;

            if (string.Equals(hint?.Context, "table", StringComparison.OrdinalIgnoreCase)
                || expLower.Contains("table") || expLower.Contains("services") || expLower.Contains("服务"))
                sem["context"] = "table";
        }

        private static bool IsBadgeColorVerification(string expLower, IntentHint hint)
        {
            // P-Fix-CJKKeywords: 中英文双语 — 徽章/状态徽章
            if (expLower.Contains("badge") || expLower.Contains("status badge")
                || expLower.Contains("徽章") || expLower.Contains("状态徽章"))
                return true;
            if ((expLower.Contains("color") || expLower.Contains("颜色")) && ContainsNamedColor(expLower))
                return true;
            return hint != null
                && string.Equals(hint.TargetType, "badge", StringComparison.OrdinalIgnoreCase)
                && !string.IsNullOrEmpty(hint.Value);
        }

        private static bool ContainsNamedColor(string expLower)
        {
            foreach (var name in new[] { "green", "gray", "grey", "red", "blue", "yellow", "orange", "white", "black" })
            {
                if (expLower.Contains(name))
                    return true;
            }
            // P-Fix-CJKKeywords: 中英文双语颜色名
            foreach (var name in new[] { "绿色", "灰色", "红色", "蓝色", "黄色", "橙色", "白色", "黑色", "紫色", "粉色", "棕色" })
            {
                if (expLower.Contains(name))
                    return true;
            }
            return false;
        }

        private static System.Collections.Generic.List<string> ExtractAllQuoted(string text)
        {
            var list = new System.Collections.Generic.List<string>();
            if (string.IsNullOrWhiteSpace(text)) return list;
            // P-Fix-CJKQuotes: support CJK quote chars ‘’“” in addition to ASCII quotes.
            // Consistent with ExtractQuoted and ExtractTableColumnName.
            const string Q = @"['""‘’“”]";
            foreach (Match m in Regex.Matches(text, Q + @"([^'""‘’“”]+)" + Q))
            {
                if (m.Success && !string.IsNullOrWhiteSpace(m.Groups[1].Value))
                    list.Add(m.Groups[1].Value);
            }
            return list;
        }

        private static string ExtractQuoted(string text)
        {
            if (string.IsNullOrWhiteSpace(text))
                return null;
            // P-Fix-CJKQuotes: support CJK quote chars ‘’“” (U+2018/U+2019/U+201C/U+201D)
            // in addition to ASCII quotes (U+0027/U+0022). Step actions authored in
            // Chinese typically use ‘’“” (e.g. 验证‘Retry Transcription’窗口存在).
            // The previous ASCII-only regex caused these quotes to not be recognized
            // → sem["label"] stayed null → label="" → verify failed.
            // Consistent with ExtractTableColumnName's Q const.
            const string Q = @"['""‘’“”]";
            var m = Regex.Match(text, Q + @"([^'""‘’“”]+)" + Q);
            return m.Success ? m.Groups[1].Value : null;
        }

        private static string ExtractColorToken(string text)
        {
            if (string.IsNullOrWhiteSpace(text))
                return null;
            var hex = Regex.Match(text, @"#[0-9a-fA-F]{3,8}\b");
            if (hex.Success)
                return hex.Value;
            var rgb = Regex.Match(text, @"rgba?\([^)]+\)", RegexOptions.IgnoreCase);
            if (rgb.Success)
                return rgb.Value;
            var paren = Regex.Match(text, @"\(\s*(\w+)\s+colou?r\s*\)", RegexOptions.IgnoreCase);
            if (paren.Success)
                return paren.Groups[1].Value.ToLowerInvariant();
            var word = Regex.Match(text,
                @"\b(red|green|blue|yellow|orange|purple|pink|brown|black|white|gray|grey|cyan|magenta|lime|navy|teal|silver|gold)\s+colou?r\b",
                RegexOptions.IgnoreCase);
            if (word.Success)
                return word.Groups[1].Value.ToLowerInvariant();
            // P-Fix-CJKKeywords: 中英文双语颜色名 — 归一化为英文 token 以与下游颜色匹配逻辑对齐
            var cjkColorMap = new System.Collections.Generic.Dictionary<string, string>(System.StringComparer.OrdinalIgnoreCase)
            {
                {"红色","red"},{"绿色","green"},{"蓝色","blue"},{"黄色","yellow"},
                {"橙色","orange"},{"紫色","purple"},{"粉色","pink"},{"棕色","brown"},
                {"黑色","black"},{"白色","white"},{"灰色","gray"},
            };
            foreach (var kv in cjkColorMap)
            {
                if (text.IndexOf(kv.Key, StringComparison.OrdinalIgnoreCase) >= 0)
                    return kv.Value;
            }
            foreach (var name in new[] { "green", "gray", "grey", "red", "blue", "yellow", "orange", "white", "black" })
            {
                if (text.IndexOf(name, StringComparison.OrdinalIgnoreCase) >= 0)
                    return name;
            }
            return null;
        }

        private static bool ImpliesAllMatchingBadges(string expLower)
        {
            // P-Fix-CJKKeywords: 中英文双语 (services/badges/tags/each/every/all + 服务/徽章/标签/每个/所有/全部)
            return expLower.Contains("services") || expLower.Contains("badges") || expLower.Contains("tags")
                || expLower.Contains(" each ") || expLower.Contains(" every ") || expLower.Contains(" all ")
                || expLower.Contains("服务") || expLower.Contains("徽章") || expLower.Contains("标签")
                || expLower.Contains("每个") || expLower.Contains("所有") || expLower.Contains("全部");
        }

        /// <summary>
        /// Detect datetime range verification: "verify all Created datetime values are within start to end"
        /// or "验证表格'Created'列显示的时间都在搜索时间范围内"
        /// P-Fix-CJKKeywords: 中英文双语支持 (datetime/时间/日期 + within/range/范围/内)
        /// </summary>
        private static bool IsDatetimeRangeVerification(string expLower, string verifyText)
        {
            // English: datetime + within/range
            if (expLower.Contains("datetime") && (expLower.Contains("within") || expLower.Contains("range")))
                return true;
            // Chinese: 时间 + 范围/内
            if (expLower.Contains("时间") && (expLower.Contains("范围") || expLower.Contains("内")))
                return true;
            // Chinese: 日期 + 范围
            if (expLower.Contains("日期") && expLower.Contains("范围"))
                return true;
            // Cross: datetime + 范围/内 (mixed)
            if (expLower.Contains("datetime") && (expLower.Contains("范围") || expLower.Contains("内")))
                return true;
            // Cross: 时间/日期 + within/range (mixed)
            if ((expLower.Contains("时间") || expLower.Contains("日期")) && (expLower.Contains("within") || expLower.Contains("range")))
                return true;
            return false;
        }

        /// <summary>
        /// Apply datetime_range assertion. Extract column name and start/end values.
        /// Column: from hint.Column, hint.Label, or quoted text before "列/column".
        /// Start/End: from hint.Value (format "start~end") or quoted datetime values in text.
        /// </summary>
        private static void ApplyDatetimeRangeAssertion(
            JObject jo, JObject target, JObject sem,
            string verifyText, string expLower, IntentHint hint)
        {
            jo["assertion"] = new JObject
            {
                ["type"] = "datetime_range"
            };

            sem["context"] = "table";
            target["type"] = "cell";
            sem["row"] = "all";

            // Resolve column name
            string columnName = null;
            if (hint != null)
            {
                if (!string.IsNullOrEmpty(hint.Column))
                    columnName = hint.Column;
                else if (!string.IsNullOrEmpty(hint.Label))
                    columnName = hint.Label;
            }
            if (string.IsNullOrEmpty(columnName))
                columnName = ExtractTableColumnName(verifyText);
            if (string.IsNullOrEmpty(columnName))
            {
                // Fallback: extract quoted text before "列"
                var m = Regex.Match(verifyText, @"['""]([^'""]+)['""]\s*列", RegexOptions.IgnoreCase);
                if (m.Success)
                    columnName = m.Groups[1].Value.Trim();
            }
            if (!string.IsNullOrEmpty(columnName))
                sem["column"] = columnName;

            // Resolve start/end from hint.Value (format "start~end")
            string rangeStart = null;
            string rangeEnd = null;
            if (hint != null && !string.IsNullOrEmpty(hint.Value))
            {
                var parts = hint.Value.Split('~');
                if (parts.Length == 2)
                {
                    rangeStart = parts[0].Trim();
                    rangeEnd = parts[1].Trim();
                }
            }

            // Fallback: extract datetime values from text
            if (string.IsNullOrEmpty(rangeStart) || string.IsNullOrEmpty(rangeEnd))
            {
                var dtMatches = Regex.Matches(verifyText,
                    @"\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?");
                if (dtMatches.Count >= 2)
                {
                    rangeStart = rangeStart ?? dtMatches[0].Value;
                    rangeEnd = rangeEnd ?? dtMatches[1].Value;
                }
            }

            if (!string.IsNullOrEmpty(rangeStart))
                jo["assertion"]["start"] = rangeStart;
            if (!string.IsNullOrEmpty(rangeEnd))
                jo["assertion"]["end"] = rangeEnd;

            // Also set value for backward compatibility (verify_engine reads value as "start~end")
            if (!string.IsNullOrEmpty(rangeStart) && !string.IsNullOrEmpty(rangeEnd))
                jo["value"] = $"{rangeStart}~{rangeEnd}";
        }

        internal static string TryExtractBadgeLabel(string verifyText, string colorToken)
        {
            return ExtractBadgeLabel(verifyText, colorToken);
        }

        private static string ExtractBadgeLabel(string expectation, string colorToken)
        {
            foreach (var q in ExtractAllQuoted(expectation))
            {
                if (string.IsNullOrWhiteSpace(q))
                    continue;
                if (string.Equals(q, colorToken, StringComparison.OrdinalIgnoreCase))
                    continue;
                if (q.StartsWith("#", StringComparison.Ordinal) ||
                    q.StartsWith("rgb", StringComparison.OrdinalIgnoreCase))
                    continue;
                return q;
            }
            return null;
        }

        /// <summary>
        /// Merge action + expectation for verify parsing. Edit View often puts full verify text in action column.
        /// </summary>
        internal static string ResolveVerifyText(TestStep step)
        {
            return ResolveVerifyText(step?.Action, step?.Expectation);
        }

        internal static string ResolveVerifyText(string action, string expectation)
        {
            action = (action ?? "").Trim();
            expectation = (expectation ?? "").Trim();
            if (string.IsNullOrEmpty(action))
                return expectation;
            if (string.IsNullOrEmpty(expectation))
                return action;
            if (string.Equals(action, expectation, StringComparison.OrdinalIgnoreCase))
                return action;
            if (action.IndexOf(expectation, StringComparison.OrdinalIgnoreCase) >= 0)
                return action;
            if (expectation.IndexOf(action, StringComparison.OrdinalIgnoreCase) >= 0)
                return expectation;
            var actionIsVerify = OrchestratorStepExecutor.IsReadOnlyStep(action, null);
            var expIsVerify = OrchestratorStepExecutor.IsReadOnlyStep(null, expectation);
            if (actionIsVerify && !expIsVerify)
                return action;
            if (expIsVerify && !actionIsVerify)
                return expectation;
            return action + " " + expectation;
        }

        internal static string TryExtractColorToken(string text)
        {
            return ExtractColorToken(text);
        }

        /// <summary>
        /// Enforce table verify schema: column names belong in semantic_locator.column (not label).
        /// StandardizeTestSteps may emit label for a table column; VerifyEngine only reads column.
        /// </summary>
        private static void ApplyTableVerifySemanticSchema(
            JObject sem, JObject target, IntentHint hint, string verifyText)
        {
            var context = sem["context"]?.Value<string>() ?? hint?.Context ?? "";
            if (!string.Equals(context, "table", StringComparison.OrdinalIgnoreCase))
                return;

            var targetType = target["type"]?.Value<string>() ?? hint?.TargetType ?? "";
            var expLower = (verifyText ?? "").ToLowerInvariant();
            var isTableCellVerify = string.Equals(targetType, "cell", StringComparison.OrdinalIgnoreCase)
                || string.Equals(targetType, "column", StringComparison.OrdinalIgnoreCase)
                || expLower.Contains("列")
                || expLower.Contains("column")
                || expLower.Contains("首行")
                || expLower.Contains("第一行")
                || expLower.Contains("first row");

            if (!isTableCellVerify)
                return;

            if (target["type"] == null)
                target["type"] = "cell";

            if (sem["column"] == null)
            {
                if (hint != null && !string.IsNullOrEmpty(hint.Column))
                    sem["column"] = hint.Column;
                else if (hint != null && !string.IsNullOrEmpty(hint.Label))
                    sem["column"] = hint.Label;
                else
                {
                    var extracted = ExtractTableColumnName(verifyText);
                    if (!string.IsNullOrEmpty(extracted))
                        sem["column"] = extracted;
                }
            }

            if (sem["row"] == null)
            {
                if (hint != null && !string.IsNullOrEmpty(hint.Row))
                    sem["row"] = hint.Row;
                else if (verifyText.Contains("首行") || verifyText.Contains("第一行")
                    || expLower.Contains("first row"))
                    sem["row"] = "first";
            }

            var columnName = sem["column"]?.Value<string>();
            var labelName = sem["label"]?.Value<string>();
            if (!string.IsNullOrEmpty(columnName)
                && !string.IsNullOrEmpty(labelName)
                && string.Equals(columnName, labelName, StringComparison.OrdinalIgnoreCase))
            {
                sem.Remove("label");
            }
        }

        internal static string ExtractTableColumnName(string verifyText)
        {
            if (string.IsNullOrWhiteSpace(verifyText))
                return null;

            // P-Fix-CJKQuotes: include CJK quote chars (U+2018/U+2019/U+201C/U+201D)
            // in addition to ASCII quotes (U+0027/U+0022). Step actions authored in
            // Chinese typically use ‘ ’ “ ” (e.g. 验证表格首行‘Import Status’列),
            // and the previous ASCII-only character class caused these quotes to be
            // captured as part of the column name → VerifyEngine received
            // column="‘Import Status’" → "Cell not found: column=‘Import Status’".
            // The QuoteChars const is referenced by all three patterns below.
            const string Q = @"['""‘’“”]";

            var afterRow = Regex.Match(
                verifyText,
                @"(?:首行|第一行|first row)\s*" + Q + @"?([^'""‘’“”\n]+?)" + Q + @"?\s*列",
                RegexOptions.IgnoreCase);
            if (afterRow.Success)
                return afterRow.Groups[1].Value.Trim();

            var quotedBeforeColumn = Regex.Match(
                verifyText, Q + @"([^'""‘’“”]+)" + Q + @"\s*列", RegexOptions.IgnoreCase);
            if (quotedBeforeColumn.Success)
                return quotedBeforeColumn.Groups[1].Value.Trim();

            var englishColumn = Regex.Match(
                verifyText,
                @"\bcolumn\s*" + Q + @"?([^'""‘’“”\s,]+(?:\s+[^'""‘’“”\s,]+)*)" + Q + @"?",
                RegexOptions.IgnoreCase);
            if (englishColumn.Success)
                return englishColumn.Groups[1].Value.Trim();

            // P-Fix-BareColumnName: Match bare (unquoted) English column names between "表格" and "列".
            // Evidence: runGuid=7a5b3e42 Step9 "验证表格Target Language列文本没有highlighted"
            // → "Target Language" is not quoted, patterns 1-3 don't match → column="" →
            // highlighted assertion fails with "Highlight target not found: ".
            // Also covers "验证表格Task Status列显示Declined" etc.
            var bareEnglishColumn = Regex.Match(
                verifyText,
                @"表格([A-Za-z][A-Za-z\s]*?)\s*列",
                RegexOptions.IgnoreCase);
            if (bareEnglishColumn.Success)
                return bareEnglishColumn.Groups[1].Value.Trim();

            return null;
        }
    }
}
