using Newtonsoft.Json;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Microsoft.EntityFrameworkCore;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestCaseVariableEntity")]
    [Index(nameof(TestCaseId), nameof(ContractType), nameof(UserVarName), nameof(step_no), IsUnique = true, Name = "IX_TestCaseVariableEntity_UniqueContract")]
    public class TestCaseVariableEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        /// <summary>
        /// 套件ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }
        /// <summary>
        /// 契约类型：In或Out
        /// </summary>
        public VariableContractTypeEnum? ContractType { get; set; }
        /// <summary>
        /// 用户定义的变量名
        /// </summary>
        [MaxLength(200)]
        public string UserVarName { get; set; }
        /// <summary>
        /// MCP工具的参数名
        /// </summary>
        public string McpParamName { get; set; }
        /// <summary>
        /// 运行时的真实值
        /// </summary>
        public string OriginalValue { get; set; }
        /// <summary>
        /// Resolved runtime value (only for Out variables, updated by AI Agent callback)
        /// </summary>
        public string ResolvedValue { get; set; }
        public int ResolvedValueVersion { get; set; }
        public int ResolvedValueSource { get; set; }
        /// <summary>
        /// 变量状态：等待输入、自动分配、用户覆盖
        /// </summary>
        public YiSha.Enum.AIMCPPlaywright.VariableStateEnum? VariableState { get; set; }
        /// <summary>
        /// 变量描述
        /// </summary>
        public string Description { get; set; }
        /// <summary>
        /// 排序字段
        /// </summary>
        public int? Sort { get; set; }
        /// <summary>
        /// 变量来源
        /// </summary>
        public VariableSourceEnum? Source { get; set; }
        /// <summary>
        /// 测试用例标准步骤序号
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public int? step_no { get; set; }
        public bool ContainsBuiltin { get; set; }
        public string BuiltinExpression { get; set; }
        [Column("LastRunGuid")]
        public string LastRunBatchGuid { get; set; }
    }
}