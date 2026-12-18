using Newtonsoft.Json;
using System;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestCaseVariableHistoryEntity")]
    public class TestCaseVariableHistoryEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }
        /// <summary>
        /// 用户定义的变量名
        /// </summary>
        public string UserVarName { get; set; }
        /// <summary>
        /// 变量值
        /// </summary>
        public string VariableValue { get; set; }
        /// <summary>
        /// 变更类型：auto_assigned, user_overridden, system_reset
        /// </summary>
        public string ChangeType { get; set; }
        /// <summary>
        /// 变更时间
        /// </summary>
        public DateTime? ChangeTime { get; set; }
        /// <summary>
        /// 变更人
        /// </summary>
        public string Changer { get; set; }
        /// <summary>
        /// 变更原因
        /// </summary>
        public string ChangeReason { get; set; }
    }
}