using System.ComponentModel.DataAnnotations.Schema;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("IntentEntity")]
    public class IntentEntity : BaseExtensionEntity
    {
        public long TestcaseId { get; set; }
        /// <summary>
        /// 意图名称
        /// </summary>
        public string IntentName { get; set; }
        /// <summary>
        /// 角色
        /// </summary>
        public string Role { get; set; }
    }
}
