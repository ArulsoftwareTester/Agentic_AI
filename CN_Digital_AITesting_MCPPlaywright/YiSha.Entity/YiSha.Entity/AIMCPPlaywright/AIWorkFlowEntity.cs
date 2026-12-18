using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("AIWorkFlowEntity")]
    public class AIWorkFlowEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 
        /// </summary>
        [MaxLength(200)]
        public string Name { get; set; }
        public string Description { get; set; }
        [MaxLength(500)]
        public string BaseUrl { get; set; }
        [MaxLength(200)]
        public string ApiKey { get; set; }
        /// <summary>
        /// 工作流类型
        /// </summary>
        public WorkFlowEnum? WorkFlowEnum { get; set; }
        /// <summary>
        /// 项目ID
        /// </summary>
        public long? ProjectId { get; set; }
    }
}
