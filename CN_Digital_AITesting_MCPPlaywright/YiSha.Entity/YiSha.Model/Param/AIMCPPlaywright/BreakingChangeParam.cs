using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-10-22 14:21
    /// 描 述：实体查询类
    /// </summary>
    public class BreakingChangeListParam
    {
        public string Module { get; set; }
        public string ChangeID { get; set; }
        public string ReleaseVersion { get; set; }

        /// <summary>
        /// 变更状态 (0待处理 1处理中 2已完成)
        /// </summary>
        public ChangeStatusEnum? ChangeStatus { get; set; }
        /// <summary>
        /// 对比状态 更新0、删除1、新增2,无变动4
        /// </summary>
        public CompareStatusEnum? CompareStatus { get; set; }
        public string BatchId { get; set; }
    }
}
