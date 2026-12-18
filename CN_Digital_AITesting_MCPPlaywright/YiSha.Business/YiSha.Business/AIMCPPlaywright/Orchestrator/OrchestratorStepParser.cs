using System.Collections.Generic;
using System.Linq;
using Newtonsoft.Json.Linq;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    internal static class OrchestratorStepParser
    {
        public static List<TestStep> ParseStandardizedSteps(string json, bool stripLockedScript = false)
        {
            try
            {
                var obj = JObject.Parse(json);
                var steps = obj["steps"] as JArray;
                if (steps == null) return new List<TestStep>();

                return steps.Select(s => new TestStep
                {
                    StepNo = s["step_no"]?.Value<int>() ?? 0,
                    Action = s["action"]?.Value<string>() ?? "",
                    Expectation = s["expectation"]?.Value<string>() ?? "",
                    /* P0-A: 结构化意图提示，由标准化阶段 LLM 产出。
                       intent_hint 可能是对象或字符串，统一序列化为字符串存储。 */
                    IntentHint = SerializeIntentHint(s["intent_hint"]),
                    /* P-Fix-RecordIntentHint: immutable recorder-produced intent hint.
                       Carries recorded_locator + container_anchor from MCP nl_converter.
                       Survives standardization (PreserveRecorderFieldsThroughStandardization
                       copies it from input to output). Cleared by TestStepSaveMergeHelper
                       when user edits the step. FastPath prefers this over IntentHint. */
                    RecordIntentHint = SerializeIntentHint(s["record_intenthint"]),
                    /* P0: RunFromStart must never use locked scripts.
                       stripLockedScript=true forces LockedStepScript to empty,
                       providing defense-in-depth even if JSON contains stale lockedStepScript. */
                    LockedStepScript = stripLockedScript ? "" : (s["lockedStepScript"]?.Value<string>() ?? ""),
                    /* MCP 工具调用字段 (对应 Dify YAML 中的 MCPToolCallName/UseMcpToolCall/MCPToolCallInput) */
                    McpToolCallName = s["mcpToolCallName"]?.Value<string>() ?? "",
                    UseMcpToolCall = s["useMcpToolCall"]?.Value<int>() ?? 0,
                    McpToolCallInput = s["mcpToolCallInput"]?.Value<string>() ?? ""
                }).ToList();
            }
            catch
            {
                return new List<TestStep>();
            }
        }

        /// <summary>
        /// 将 intent_hint JToken 序列化为紧凑 JSON 字符串。
        /// 接受对象或字符串输入，输出统一为字符串。null/空返回 ""。
        /// </summary>
        private static string SerializeIntentHint(JToken token)
        {
            if (token == null || token.Type == JTokenType.Null) return "";
            if (token.Type == JTokenType.String)
            {
                var str = token.Value<string>();
                if (string.IsNullOrWhiteSpace(str)) return "";
                // 字符串内容可能是 JSON，校验后原样返回
                try { JObject.Parse(str); return str; } catch { return ""; }
            }
            if (token.Type == JTokenType.Object)
            {
                return token.ToString(Newtonsoft.Json.Formatting.None);
            }
            return "";
        }
    }
}