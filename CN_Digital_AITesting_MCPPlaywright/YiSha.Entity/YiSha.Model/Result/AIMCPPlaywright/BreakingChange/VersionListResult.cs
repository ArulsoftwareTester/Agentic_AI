using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Permissions;
using System.Text;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Model.Result.AIMCPPlaywright.BreakingChange
{
    /// <summary>
    /// 版本结果实体类
    /// </summary>
    public class VersionListResult
    {
        /// <summary>
        /// 版本号
        /// </summary>
        public string Version { get; set; }
        /// <summary>
        /// 变更状态 (0待处理 1处理中 2已完成)
        /// </summary>
        public ChangeStatusEnum? ChangeStatus { get; set; }

        public string batchId { get; set; }
    }
}
