using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;
namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("MCPToolScreenshotEntity")]
    public class MCPToolScreenshotEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long MCPToolId { get; set; }
        public string Screenshoot { get; set; }
        public string Comments { get; set; }
    }
}
