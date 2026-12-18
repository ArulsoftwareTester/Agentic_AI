using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-11-11 15:13
    /// 描 述：环境信息实体查询类
    /// </summary>
    public class EnvironmentListParam
    {
        /// <summary>
        /// 环境名称
        /// </summary>
        /// <returns></returns>
        public string EnvironmentName { get; set; }
        /// <summary>
        /// 是否默认
        /// </summary>
        /// <returns></returns>
        public bool? IsDefault { get; set; }
        /// <summary>
        /// 目标服务地址
        /// </summary>
        /// <returns></returns>
        public string TargetServerURL { get; set; }
        public string ProjectId { get; set; }
    }
}
