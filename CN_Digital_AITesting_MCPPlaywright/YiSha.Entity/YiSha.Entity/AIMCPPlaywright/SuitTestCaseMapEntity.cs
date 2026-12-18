using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("SuitTestCaseMapEntity")]
    public class SuitTestCaseMapEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuitId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
    }
}
