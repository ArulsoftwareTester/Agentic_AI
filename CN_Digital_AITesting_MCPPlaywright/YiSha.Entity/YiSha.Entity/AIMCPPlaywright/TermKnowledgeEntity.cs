using System.ComponentModel.DataAnnotations.Schema;
using System.Text.Json.Serialization;
using YiSha.Util;
namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// 知识库表
    /// </summary>
    [Table("TermKnowledgeEntity")]
    public class TermKnowledgeEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long? SuiteId { get; set; }
        public string? SuiteName { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestCaseId { get; set; }
        public string? TestCaseName { get; set; }
        /// <summary>
        /// 知识点
        /// </summary>
        public string TermKnowledge { get; set; }
    }
}
