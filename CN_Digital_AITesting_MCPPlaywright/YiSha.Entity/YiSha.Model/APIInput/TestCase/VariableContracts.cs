using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// 变量契约JSON结构
    /// </summary>
    public class VariableContracts
    {
        /// <summary>
        /// 变量契约列表
        /// </summary>
        public List<VariableContract> Variables { get; set; }
    }

    /// <summary>
    /// 单条变量契约 UPSERT 输入（Phase B Task B7.1）
    /// 用于 POST /TestCaseVariable/UpdateContract
    /// </summary>
    public class TestCaseVariableContractInput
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
        /// 测试用例标准步骤序号
        /// </summary>
        public int step_no { get; set; }

        /// <summary>
        /// 用户变量名
        /// </summary>
        public string UserVarName { get; set; }

        /// <summary>
        /// 契约类型（In/Out 字符串）
        /// </summary>
        public string ContractType { get; set; }
    }
    
    /// <summary>
    /// 变量契约
    /// </summary>
    public class VariableContract
    {
        /// <summary>
        /// 测试用例ID
        /// </summary>
        public string TestCaseId { get; set; }
        
        /// <summary>
        /// 契约类型（In/Out）
        /// </summary>
        public string ContractType { get; set; }
        
        /// <summary>
        /// 用户变量名
        /// </summary>
        public string UserVarName { get; set; }
        
        /// <summary>
        /// MCP工具参数名
        /// </summary>
        public string McpParamName { get; set; }
        
        /// <summary>
        /// 原始值
        /// </summary>
        public string OriginalValue { get; set; }

        public string ResolvedValue { get; set; }
        
        /// <summary>
        /// 步骤编号
        /// </summary>
        public int? step_no { get; set; }
        
        /// <summary>
        /// 测试用例编号
        /// </summary>
        public int? TestCaseNo { get; set; }
        
        /// <summary>
        /// 变量状态
        /// </summary>
        public string VariableState { get; set; }
        
        /// <summary>
        /// 描述
        /// </summary>
        public string Description { get; set; }
        
        /// <summary>
        /// 排序
        /// </summary>
        public int? Sort { get; set; }
    }
}