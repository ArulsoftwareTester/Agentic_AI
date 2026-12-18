using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("MCPToolEntity")]
    public class MCPToolEntity : BaseExtensionEntity
    {

        [JsonConverter(typeof(StringJsonConverter))]
        public long MCPServerId { get; set; }
        public string ToolName { get; set; }
        public string Description { get; set; }
        /// <summary>
        /// McpTool的版本号
        /// </summary>
        public int? Version { get; set; }

    }
}
