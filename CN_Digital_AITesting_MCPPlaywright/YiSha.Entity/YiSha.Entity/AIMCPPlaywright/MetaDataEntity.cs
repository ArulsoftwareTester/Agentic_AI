using Newtonsoft.Json;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;

using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// test case suite 维护表
    /// </summary>
    [Table("MetaData")]
    public class MetaDataEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteEntityId { get; set; }
        [MaxLength(200)]
        public string Name { get; set; }
        [MaxLength(200)]
        public string Value { get; set; }
    }
}
