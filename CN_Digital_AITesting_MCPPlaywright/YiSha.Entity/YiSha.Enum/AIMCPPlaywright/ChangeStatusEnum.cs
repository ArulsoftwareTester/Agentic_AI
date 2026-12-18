using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Enum.AIMCPPlaywright
{
    /// <summary>
    /// 更改状态枚举
    /// </summary>
    public enum ChangeStatusEnum
    {
        /// <summary>
        /// 待处理
        /// </summary>
        [Description("待处理")]
        Pending = 0,
        /// <summary>
        /// 处理中
        /// </summary>
        [Description("处理中")]
        Processing = 1,
        /// <summary>
        /// 已完成
        /// </summary>
        [Description("已完成")]
        Completed = 2
    }
}
