using System.Collections.Generic;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// SyncVariablesFromSteps 接口输入参数
    /// </summary>
    public class SyncVariablesFromStepsInput
    {
        /// <summary>
        /// 测试用例ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        
        /// <summary>
        /// 套件ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }

        /// <summary>
        /// 环境ID（可选，用于定位 RunHistory 记录以同步 TestStepComplete）
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        
        /// <summary>
        /// 前端传递的最新步骤列表
        /// 用于提取变量和匹配 OriginalValue
        /// </summary>
        public List<TestCaseSteps> Steps { get; set; }
        
        /// <summary>
        /// 变量契约 JSON 字符串
        /// 格式：{"Variables":[{"ContractType":"In","UserVarName":"btnName","McpParamName":"","OriginalValue":""}]}
        /// </summary>
        public string VariableContracts { get; set; }

        public bool SkipCascadeUnlock { get; set; } = false;
    }
}
