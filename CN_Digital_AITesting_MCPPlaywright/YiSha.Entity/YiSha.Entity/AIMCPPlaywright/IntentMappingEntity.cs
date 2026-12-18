using System.ComponentModel.DataAnnotations.Schema;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("IntentMappingEntity")]
    public class IntentMappingEntity : BaseExtensionEntity
    {

        public long IntentId { get; set; }
        /// <summary>
        /// 测试步骤
        /// </summary>
        public string TestStep { get; set; }
        /// <summary>
        /// 参数
        /// </summary>
        public string Parameter { get; set; }
        /// <summary>
        /// 状态
        /// </summary>
        public string Status { get; set; }
        /// <summary>
        /// 执行顺序（执行顺序号（数字越小越先执行）1,2,3）
        /// </summary>
        public int SortOrder { get; set; }

    }
}
