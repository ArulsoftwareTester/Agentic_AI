using System;
using System.Collections.Generic;
using System.Linq;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Merges UI-edited steps with existing TestStepComplete metadata (intent_hint, locked scripts, etc.).
    /// Clears stale verify color fields from intent_hint when action/expectation text changed.
    /// </summary>
    public static class TestStepSaveMergeHelper
    {
        private static readonly string[] MetadataFields =
        {
            "intent_hint", "record_intenthint", "lockedStepScript", "mcpToolCallName", "useMcpToolCall", "mcpToolCallInput"
        };

        /// <summary>
        /// Merge incoming steps (from Edit View save) with existing encoded steps.
        /// Returns Base64-encoded JSON, or incoming when no existing data.
        /// </summary>
        public static string MergeWithExisting(string existingEncoded, string incomingEncoded)
        {
            if (string.IsNullOrWhiteSpace(incomingEncoded))
                return incomingEncoded;

            var incomingRoot = ParseStepsRoot(incomingEncoded);
            if (incomingRoot == null)
                return incomingEncoded;

            var incomingSteps = incomingRoot["steps"] as JArray;
            if (incomingSteps == null || incomingSteps.Count == 0)
                return incomingEncoded;

            var existingRoot = ParseStepsRoot(existingEncoded);
            var existingByNo = IndexStepsByNo(existingRoot?["steps"] as JArray);

            foreach (var stepToken in incomingSteps.OfType<JObject>())
            {
                var stepNo = stepToken["step_no"]?.Value<int>() ?? 0;
                if (stepNo <= 0 || !existingByNo.TryGetValue(stepNo, out var existingStep))
                    continue;

                foreach (var field in MetadataFields)
                {
                    if (stepToken[field] == null && existingStep[field] != null)
                        stepToken[field] = existingStep[field].DeepClone();
                }

                var oldAction = existingStep["action"]?.Value<string>() ?? "";
                var oldExpectation = existingStep["expectation"]?.Value<string>() ?? "";
                var newAction = stepToken["action"]?.Value<string>() ?? "";
                var newExpectation = stepToken["expectation"]?.Value<string>() ?? "";

                if (!StepTextEquals(oldAction, oldExpectation, newAction, newExpectation))
                {
                    ClearStaleVerifyIntentHint(stepToken, oldAction, oldExpectation, newAction, newExpectation);
                    /* P-Fix-RecordIntentHint: when step text changes, the recorder-captured
                     * record_intenthint is stale (the recorder produced it for the OLD action).
                     * Remove it so FastPath does not use stale selector data for the new action.
                     * The standardize pass will regenerate intent_hint from the new action text;
                     * record_intenthint stays null until the step is re-recorded. */
                    if (stepToken["record_intenthint"] != null)
                    {
                        stepToken.Remove("record_intenthint");
                    }
                }
            }

            /* P-Platform-Persist: 保留 existing 根的顶层 "platform" 键（仅此键，不扩大到
             * 其他顶层键），否则 UI 保存步骤会把执行路由所需的平台标记冲掉。
             * incoming 根已有 platform 键时以 incoming 优先，不覆盖。 */
            TestPlatformHelper.PreservePlatformKey(existingRoot, incomingRoot);

            var json = incomingRoot.ToString(Formatting.None);
            return SecurityHelper.Base64Encoded(json);
        }

        /// <summary>
        /// P-Fix-NoopSave: semantic equality for TestStepComplete payloads.
        /// Used by CreateOrUpdateTestcase / SyncVariablesFromSteps to skip SaveForm
        /// when the UI re-saves unchanged steps (Run Standard always saves first).
        /// Without this, BaseModifyTime bumps on every run → IntentHints look STALE
        /// → harness re-standardize burns 1–3 minutes per click.
        /// Null/empty string, Base64 vs plain JSON, key order, formatting, and
        /// PascalCase vs camelCase property names are treated as equivalent.
        /// </summary>
        public static bool AreSemanticallyEqual(string encodedA, string encodedB)
        {
            if (string.IsNullOrWhiteSpace(encodedA) && string.IsNullOrWhiteSpace(encodedB))
                return true;
            if (string.IsNullOrWhiteSpace(encodedA) || string.IsNullOrWhiteSpace(encodedB))
                return false;

            var rootA = ParseStepsRoot(encodedA);
            var rootB = ParseStepsRoot(encodedB);
            if (rootA == null && rootB == null)
                return true;
            if (rootA == null || rootB == null)
                return false;

            return JToken.DeepEquals(CanonicalizeTscRoot(rootA), CanonicalizeTscRoot(rootB));
        }

        /// <summary>
        /// Null/whitespace-trimmed string equality for TestCase scalar fields on save.
        /// </summary>
        public static bool TextFieldEquals(string a, string b)
        {
            return string.Equals(
                (a ?? string.Empty).Trim(),
                (b ?? string.Empty).Trim(),
                StringComparison.Ordinal);
        }

        private static JObject CanonicalizeTscRoot(JObject root)
        {
            var result = new JObject();
            var platform = root["platform"]?.ToString();
            if (!string.IsNullOrWhiteSpace(platform))
                result["platform"] = platform.Trim();

            var steps = root["steps"] as JArray;
            var normalized = new JArray();
            if (steps != null)
            {
                foreach (var step in steps.OfType<JObject>()
                    .OrderBy(s => s["step_no"]?.Value<int>() ?? 0))
                {
                    normalized.Add(CanonicalizeToken(step));
                }
            }
            result["steps"] = normalized;
            return result;
        }

        private static JToken CanonicalizeToken(JToken token)
        {
            if (token == null || token.Type == JTokenType.Null)
                return JValue.CreateNull();

            if (token is JObject obj)
            {
                var result = new JObject();
                foreach (var prop in obj.Properties()
                    .OrderBy(p => p.Name, StringComparer.OrdinalIgnoreCase))
                {
                    if (prop.Value == null || prop.Value.Type == JTokenType.Null)
                        continue;
                    if (prop.Value.Type == JTokenType.String
                        && string.IsNullOrEmpty(prop.Value.Value<string>()))
                        continue;
                    result[prop.Name.ToLowerInvariant()] = CanonicalizeToken(prop.Value);
                }
                return result;
            }

            if (token is JArray arr)
            {
                var result = new JArray();
                foreach (var item in arr)
                    result.Add(CanonicalizeToken(item));
                return result;
            }

            return token.DeepClone();
        }

        private static JObject ParseStepsRoot(string encoded)
        {
            if (string.IsNullOrWhiteSpace(encoded))
                return null;
            try
            {
                var json = SecurityHelper.IsBase64String(encoded)
                    ? SecurityHelper.Base64Decoded(encoded)
                    : encoded;
                if (string.IsNullOrWhiteSpace(json))
                    return null;
                return JObject.Parse(json);
            }
            catch
            {
                return null;
            }
        }

        private static Dictionary<int, JObject> IndexStepsByNo(JArray steps)
        {
            var map = new Dictionary<int, JObject>();
            if (steps == null)
                return map;
            foreach (var token in steps.OfType<JObject>())
            {
                var no = token["step_no"]?.Value<int>() ?? 0;
                if (no > 0)
                    map[no] = token;
            }
            return map;
        }

        private static bool StepTextEquals(string oldAction, string oldExpectation, string newAction, string newExpectation)
        {
            return string.Equals(oldAction?.Trim(), newAction?.Trim(), StringComparison.Ordinal)
                && string.Equals(oldExpectation?.Trim(), newExpectation?.Trim(), StringComparison.Ordinal);
        }

        /// <summary>
        /// When verify step text changed, drop color-related intent_hint fields so execution re-parses from action/expectation.
        /// </summary>
        internal static void ClearStaleVerifyIntentHint(
            JObject stepToken,
            string oldAction,
            string oldExpectation,
            string newAction,
            string newExpectation)
        {
            if (stepToken == null)
                return;
            if (!OrchestratorStepExecutor.IsReadOnlyStep(newAction, newExpectation)
                && !OrchestratorStepExecutor.IsReadOnlyStep(oldAction, oldExpectation))
                return;

            var hintToken = stepToken["intent_hint"];
            if (hintToken == null || hintToken.Type == JTokenType.Null)
                return;

            JObject hintObj;
            if (hintToken.Type == JTokenType.String)
            {
                try
                {
                    hintObj = JObject.Parse(hintToken.Value<string>() ?? "{}");
                }
                catch
                {
                    return;
                }
            }
            else if (hintToken is JObject jo)
            {
                hintObj = jo;
            }
            else
            {
                return;
            }

            var oldText = VerifyIntentBuilder.ResolveVerifyText(oldAction, oldExpectation);
            var newText = VerifyIntentBuilder.ResolveVerifyText(newAction, newExpectation);
            var oldColor = VerifyIntentBuilder.TryExtractColorToken(oldText);
            var newColor = VerifyIntentBuilder.TryExtractColorToken(newText);

            var changed = !string.Equals(oldText, newText, StringComparison.OrdinalIgnoreCase);
            if (!changed)
                return;

            if (hintObj["value"] != null && IsColorLikeToken(hintObj["value"]?.ToString()))
                hintObj.Remove("value");

            if (hintObj["assertion"] != null)
                hintObj.Remove("assertion");

            // Sync label from new verify text when quoted badge label is present
            var newLabel = VerifyIntentBuilder.TryExtractBadgeLabel(newText, newColor);
            if (!string.IsNullOrEmpty(newLabel))
                hintObj["label"] = newLabel;

            stepToken["intent_hint"] = hintObj;
        }

        private static bool IsColorLikeToken(string token)
        {
            if (string.IsNullOrWhiteSpace(token))
                return false;
            return VerifyIntentBuilder.TryExtractColorToken(token) != null;
        }
    }
}
