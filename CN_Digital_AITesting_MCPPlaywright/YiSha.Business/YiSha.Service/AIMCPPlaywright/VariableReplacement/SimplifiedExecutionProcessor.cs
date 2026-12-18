using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    public class SimplifiedExecutionProcessor : IVariableProcessor
    {
        private static readonly Regex EmptyBracePattern = new Regex(@"\{\s*\}", RegexOptions.Compiled);

        public Task<VariableProcessingResult> ProcessAsync(VariableProcessingContext context)
        {
            try
            {
                if (string.IsNullOrEmpty(context.Content))
                {
                    return Task.FromResult(VariableProcessingResult.Ok(string.Empty));
                }

                var inputVariables = context.InputVariables;
                if (inputVariables == null || !inputVariables.Any())
                {
                    return Task.FromResult(VariableProcessingResult.Ok(context.Content));
                }

                bool isBase64 = SecurityHelper.IsBase64String(context.Content);
                string plainText = isBase64 ? SecurityHelper.Base64Decoded(context.Content) : context.Content;

                string result = ReplaceVariablesInSteps(plainText, inputVariables);

                string output = isBase64 ? SecurityHelper.Base64Encoded(result) : result;
                return Task.FromResult(VariableProcessingResult.Ok(output));
            }
            catch (Exception ex)
            {
                LogHelper.Error($"SimplifiedExecutionProcessor failed: {ex.Message}", ex);
                return Task.FromResult(VariableProcessingResult.Fail(ex.Message));
            }
        }

        private static string ReplaceVariablesInSteps(string json, Dictionary<string, string> inputVariables)
        {
            if (string.IsNullOrEmpty(json))
                return json;

            try
            {
                var stepObj = JObject.Parse(json);
                var steps = stepObj["steps"] as JArray;
                if (steps == null)
                {
                    return ReplaceVariablesSimple(json, inputVariables);
                }

                var paramSet = new HashSet<string>(inputVariables.Keys, StringComparer.OrdinalIgnoreCase);

                foreach (JObject step in steps)
                {
                    var parameter = step["parameter"]?.ToString();
                    if (string.IsNullOrEmpty(parameter) || !paramSet.Contains(parameter))
                        continue;

                    if (!inputVariables.TryGetValue(parameter, out string resolvedValue) || string.IsNullOrEmpty(resolvedValue))
                        continue;

                    var actionToken = step["action"];
                    if (actionToken == null) continue;

                    string action = actionToken.ToString();
                    string newAction = action;

                    if (EmptyBracePattern.IsMatch(newAction))
                    {
                        newAction = EmptyBracePattern.Replace(newAction, resolvedValue, 1);
                    }
                    else
                    {
                        string placeholder = $"{{{parameter}}}";
                        if (newAction.Contains(placeholder))
                        {
                            newAction = newAction.Replace(placeholder, resolvedValue);
                        }
                    }

                    if (newAction != action)
                    {
                        step["action"] = newAction;
                    }
                }

                return stepObj.ToString(Newtonsoft.Json.Formatting.None);
            }
            catch
            {
                return ReplaceVariablesSimple(json, inputVariables);
            }
        }

        internal static string ReplaceVariablesSimple(string content, Dictionary<string, string> inputVariables)
        {
            if (string.IsNullOrEmpty(content) || inputVariables == null || !inputVariables.Any())
                return content;

            string result = content;
            foreach (var kv in inputVariables.OrderByDescending(x => x.Key.Length))
            {
                result = result.Replace($"{{{kv.Key}}}", kv.Value);
            }
            return result;
        }
    }
}