using System.ComponentModel.DataAnnotations.Schema;
using System.Text.Json.Serialization;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TerminologyEntity")]
    public class TerminologyEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        public string Word { get; set; }
        public string Explaination { get; set; }
        public char FirstChar { get; set; }
        public MCPToolEnum? MCPTool { get; set; }
    }
}
