using System;
using System.Collections.Generic;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 确认导入参数类
    /// </summary>
    public class BreakingChangeConfirmParam
    {
        /// <summary>
        /// Breaking Changes列表
        /// </summary>
        public List<BreakingChangeEntity> BreakingChangesList { get; set; }

        /// <summary>
        /// New Features列表
        /// </summary>
        public List<BreakingChangeEntity> NewFeaturesList { get; set; }

        /// <summary>
        /// 版本号
        /// </summary>
        public string ReleaseVersion { get; set; }
    }
}