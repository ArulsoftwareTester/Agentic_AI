using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("BatchRunRelationShipEntity")]
    public class BatchRunRelationShipEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 批次运行Id
        /// </summary>
        public long BatchRunId { get; set; }
        /// <summary>
        /// 测试人员
        /// </summary>
        public string Tester { get; set; }
        [MaxLength(200)]
        public string Module { get; set; }
    }
}
