using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Enum.AIMCPPlaywright
{
    /// <summary>
    /// SiteAware同步状态
    /// </summary>
    public enum SiteAwareRunStatusEmun
    {
        /// <summary>
        /// 未开始
        /// </summary>
        [Description("NoStart")]
        NoStart = 0,
        /// <summary>
        /// 进行中
        /// </summary>
        [Description("Inprogress")]
        Inprogress = 1,
        /// <summary>
        /// 已完成
        /// </summary>
        [Description("Completed")]
        Completed = 2
    }
}
