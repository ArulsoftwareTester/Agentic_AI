using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using Newtonsoft.Json;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult
{
    public class TestCaseRunResultOutput
    {
        public bool Started { get; set; } = false;
        public bool TestStepsOptimized { get; set; } = false;
        public bool ScriptGenerated { get; set; } = false;
        public bool VideoSaved { get; set; } = false;
        public bool Finished { get; set; } = false;
        public List<TestCaseRunResultOutPutEntity> StepsDetail { get; set; }
        public List<string> ScreenShortList { get; set; }
        public List<TestCaseSteps> Steps { get; set; }
        public string VideoUrl { get; set; }
        public bool UseMCPToolCall { get; set; } = false;
        public string MCPToolCallInput { get; set; }
        public string FailurePhase { get; set; }
        public string FailureMessage { get; set; }
        public string FailureSuggestion { get; set; }
        public string RunBatchGuid { get; set; }
        public string RunGuid { get; set; }
        /// <summary>
        /// 逻辑运行标识：按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定不变。
        /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
        /// 前端可用于稳定标识同一用例的运行记录，跨 run 不变。
        /// </summary>
        public string LogicalRunGuid { get; set; }
        public List<ExecutionTraceItem> ExecutionTraces { get; set; }
    }

    public class ExecutionTraceItem
    {
        public string Phase { get; set; }
        public string Status { get; set; }
        public int? DurationMs { get; set; }
        public string ErrorMessage { get; set; }
        public string Suggestion { get; set; }
    }
    public class TestCaseRunResultOutPutEntity
    {
        /// <summary>
        /// Original step number (1-based) from the test case definition.
        /// P-Fix-StepOffset: allows frontend to match StepsDetail entries with
        /// displaySteps by step_no, regardless of auxiliary-step filtering.
        /// Without this, index-based matching breaks when backend filters
        /// auxiliary steps from StepsDetail but frontend doesn't (or vice versa).
        /// </summary>
        public int StepNo { get; set; }
        public string TestSteps { get; set; }
        public string ExpectResult { get; set; }
        public string ActualResult { get; set; }
        public bool IsMCPTool { get; set; } = false;
        public string MCPToolId { get; set; }
        /// <summary>
        /// 变量契约类型：1=In参数，2=Out参数，null=未设置
        /// 数据来源：从 TestStepComplete 解析的 steps 中匹配获取
        /// </summary>
        public VariableContractTypeEnum? ContractType { get; set; }
        /// <summary>
        /// Screenshots belonging to this specific step
        /// </summary>
        public List<string> ScreenShortUrls { get; set; } = new List<string>();
        public bool IsSuccess
        {
            get
            {
                if (string.IsNullOrEmpty(ActualResult)) return false;
                // ActualResult 可能是 Base64 编码的，需要先解码再判断
                // P2-Fix: MCP 脚本可能返回 status=passed 或 status=success，两者都视为成功
                // 与 MCP 端 L1 verify 入口 _l1_status in ("passed","success") 保持一致
                try
                {
                    var decoded = YiSha.Util.SecurityHelper.Base64Decoded(ActualResult);
                    return decoded.Contains("\"status\":\"passed\"")
                        || decoded.Contains("\"status\": \"passed\"")
                        || decoded.Contains("\"status\":\"success\"")
                        || decoded.Contains("\"status\": \"success\"");
                }
                catch
                {
                    // 不是 Base64，直接检查原始字符串
                    return ActualResult.Contains("\"status\":\"passed\"")
                        || ActualResult.Contains("\"status\": \"passed\"")
                        || ActualResult.Contains("\"status\":\"success\"")
                        || ActualResult.Contains("\"status\": \"success\"");
                }
            }
        }
    }
    public class TestStepEntity
    {
        public List<TestCaseSteps> steps { get; set; }
    }
    public class TestCaseSteps
    {
        public int step_no { get; set; }
        public string action { get; set; }
        public string expectation { get; set; }
        /// <summary>
        /// Phase B migration: variable contracts moved to TestCaseVariableEntity table.
        /// NullValueHandling.Ignore omits this field when null (new TSC data after
        /// adapter strips it), while still allowing deserialization of old TSC data
        /// that contains it (old values are populated then stripped by TscVariableAdapter).
        /// </summary>
        [JsonProperty(NullValueHandling = NullValueHandling.Ignore)]
        public string parameter { get; set; }
        public string mcptool { get; set; }
        /// <summary>
        /// Phase B migration: variable contracts moved to TestCaseVariableEntity table.
        /// NullValueHandling.Ignore omits this field when null (new TSC data after
        /// adapter strips it), while still allowing deserialization of old TSC data
        /// that contains it (old values are populated then stripped by TscVariableAdapter).
        /// </summary>
        [JsonProperty(NullValueHandling = NullValueHandling.Ignore)]
        public VariableContractTypeEnum? contractType { get; set; }
        public string lockedStepScript { get; set; }
        /// <summary>
        /// Intent hint produced by Standardize phase. Must be preserved through
        /// API round-trip (Run Standard) so the LLM standardizer detects Mode 2
        /// (re-standardize) instead of Mode 1 (first-time standardize). Without
        /// this field, ASP.NET model binding silently drops intent_hint, causing
        /// the LLM to rewrite user-edited action/expectation text.
        /// Type is object so Newtonsoft.Json round-trips the JToken unchanged.
        /// </summary>
        public object intent_hint { get; set; }
    }
}
