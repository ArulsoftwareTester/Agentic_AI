using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestGroupEntity")]
    public class TestGroupEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 项目ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        /// <summary>
        /// 环境ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        /// <summary>
        /// 测试组名称
        /// </summary>
        public string Groupname { get; set; }
        /// <summary>
        /// 状态组状态：1=启用 0=禁用
        /// </summary>
        public int Status { get; set; }
        /// <summary>
        /// 描述
        /// </summary>
        public int GroupDesc { get; set; }
    }
}
