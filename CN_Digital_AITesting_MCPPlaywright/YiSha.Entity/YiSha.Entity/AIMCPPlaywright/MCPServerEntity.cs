using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("MCPServerEntity")]
    public class MCPServerEntity : BaseExtensionEntity
    {
        public string URL { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
    }
}
