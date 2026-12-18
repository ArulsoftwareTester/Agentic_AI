using Newtonsoft.Json;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestCaseReferenceEntity")]
    public class TestCaseReferenceEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long ReferenceTestCaseId { get; set; }
    }
}
