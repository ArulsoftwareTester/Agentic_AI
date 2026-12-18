using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-11-11 15:10
    /// 描 述：平台账号信息实体查询类
    /// </summary>
    public class AgentAccountSecretListParam
    {
        /// <summary>
        /// 账号名
        /// </summary>
        /// <returns></returns>
        public string AccountName { get; set; }
        /// <summary>
        /// 是否默认
        /// </summary>
        /// <returns></returns>
        public bool? IsDefault { get; set; }
        /// <summary>
        /// 环境Id
        /// </summary>
        /// <returns></returns>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? EnvironmentId { get; set; }
        /// <summary>
        /// 角色
        /// </summary>
        /// <returns></returns>
        public string RoleId { get; set; }

        /// <summary>
        /// proId
        /// </summary>
        /// <returns></returns>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? ProjectId { get; set; }
    }
}
