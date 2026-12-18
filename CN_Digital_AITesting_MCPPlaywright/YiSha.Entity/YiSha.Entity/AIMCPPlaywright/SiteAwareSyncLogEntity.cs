using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations.Schema;
using System.ComponentModel.DataAnnotations;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// SiteAware同步日志表
    /// </summary>
    [Table("SiteAwareSyncLogEntity")]
    public class SiteAwareSyncLogEntity : BaseExtensionEntity
    {

        /// <summary>
        ///   环境ID
        /// </summary>
        public long EnvironmentId { get; set; }
        /// <summary>
        /// 项目ID
        /// </summary>
        public long ProjectId { get; set; }
        /// <summary>
        /// 备注信息
        /// </summary>
        /// <returns></returns>
        [StringLength(4000)]
        public string Description { get; set; }
        /// <summary>
        /// SiteAware同步状态
        /// </summary>
        public SiteAwareRunStatusEmun SiteAwareRunStatus { get; set; } = SiteAwareRunStatusEmun.NoStart;
        /// <summary>
        /// 数量
        /// </summary>
        public long? CrawledQuantity { get; set; }
        /// <summary>
        /// 角色Id
        /// </summary>
        public string? RoleId { get; set; }
    }
}
