using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("OptimizeInsightEntity")]
    public class OptimizeInsightEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long CaseTempId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long OptimizeBatchLogId { get; set; }
        public string Problem { get; set; }
        public string Optimization { get; set; }
        public string QualityInspection { get; set; }
        public string TestCaseBase64Result { get; set; }
    }
}
