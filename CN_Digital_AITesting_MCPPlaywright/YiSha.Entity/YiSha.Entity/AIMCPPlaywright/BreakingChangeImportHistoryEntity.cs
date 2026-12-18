using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("BreakingChangeImportHistoryEntity")]
    public class BreakingChangeImportHistoryEntity : BaseExtensionEntity
    {
        public string ReleaseVersion { get; set; }
        public string ChangeID { get; set; }
        public string Module { get; set; }
        public string ChangeType { get; set; }
        public string ChangeTitle { get; set; }
        public string ChangeDescription { get; set; }
        public CompareStatusEnum? CompareStatus { get; set; }
        public string ImportTime { get; set; }
        public string ImportUser { get; set; }
        /// <summary>
        /// 批次id
        /// </summary>
        public long? BatchId { get; set; }
        public string ChangeName { get; set; }
        /// <summary>
        /// 变更状态 (0待处理 1处理中 2已完成)
        /// </summary>
        public ChangeStatusEnum? ChangeStatus { get; set; }
        /// <summary>
        /// 项目id
        /// </summary>
        public long ProjectId { get; set; }
    }
}
