
using NPOI.SS.Formula.Functions;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;


namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("BreakingChangeEntity")]
    public class BreakingChangeEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 变更名称
        /// </summary>
        [MaxLength(200)]
        public string ChangeName { get; set; }
        /// <summary>
        /// 变更描述
        /// </summary>
        [MaxLength(1000)]
        public string ChangeDescription { get; set; }
        /// <summary>
        /// 变更状态 (0待处理 1处理中 2已完成)
        /// </summary>
        public ChangeStatusEnum? ChangeStatus { get; set; }
        /// <summary>
        ///版本
        /// </summary>
        public string ReleaseVersion { get; set; }
        /// <summary>
        /// 导入ID--系统自动生成
        /// </summary>
        public string ChangeID { get; set; }
        /// <summary>
        /// 模块
        /// </summary>
        public string Module { get; set; }
        /// <summary>
        /// 变更类型 更新0、删除1、新增2
        /// </summary>
        public string ChangeType { get; set; }
        /// <summary>
        /// 变更标题
        /// </summary>
        public string ChangeTitle { get; set; }
        /// <summary>
        /// 对比状态
        /// </summary>
        public CompareStatusEnum? CompareStatus { get; set; }
        /// <summary>
        /// 批次id
        /// </summary>
        public long? BatchId { get; set; }
        /// <summary>
        /// 项目id
        /// </summary>
        public long ProjectId { get; set; }
    }
}