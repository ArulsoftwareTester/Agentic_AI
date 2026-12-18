using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("CaseTempEntity")]
    public class CaseTempEntity : BaseExtensionEntity
    {
        public long ProjectId { get; set; }
        public long FileUploadId { get; set; }
        [MaxLength(100)]
        public string TestId { get; set; }
        [MaxLength(500)]
        public string TestName { get; set; }
        public string TestCaseDetail { get; set; }
        [MaxLength(200)]
        public string Module { get; set; }
        public int Priority { get; set; }
        public string ExpectedResult { get; set; }
        public string Preconditions { get; set; }
        [StringLength(200)]
        public string RoleId { get; set; }
        /// <summary>
        /// 变更状态 (0待处理 1处理中 2已完成)
        /// </summary>
        public CaseTempStatusEnum? Status { get; set; }
        public long CaseArchiveId { get; set; }
        public long OptimizeBatchLogId { get; set; }
        public string ReasonsOptimization { get; set; }

        /// <summary>
        /// Structured test steps (Base64-encoded JSON of TestStepEntity)
        /// </summary>
        public string TestStepComplete { get; set; }
    }
}
