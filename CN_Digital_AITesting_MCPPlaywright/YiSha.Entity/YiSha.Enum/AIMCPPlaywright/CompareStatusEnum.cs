using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Enum.AIMCPPlaywright
{
    /// <summary>
    /// 对比状态枚举
    /// </summary>
    public enum CompareStatusEnum
    {
        /// <summary>
        /// 更新
        /// </summary>
        [Description("更新")]
        Update = 0,
        /// <summary>
        /// 增加
        /// </summary>
        [Description("增加")]
        Add = 1,
        /// <summary>
        /// 删除
        /// </summary>
        [Description("删除")]
        Delete = 2,
        /// <summary>
        /// 无变动
        /// </summary>
        [Description("无变动")]
        NoChange = 4
    }
}
