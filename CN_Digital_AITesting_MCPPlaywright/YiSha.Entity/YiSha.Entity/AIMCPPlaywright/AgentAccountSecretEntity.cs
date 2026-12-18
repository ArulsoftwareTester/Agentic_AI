using System;
using Newtonsoft.Json;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;
using System.ComponentModel.DataAnnotations;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-11-11 15:10
    /// 描 述：平台账号信息实体类
    /// </summary>
    [Table("AgentAccountSecret")]
    public class AgentAccountSecretEntity : BaseExtensionEntity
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
        [StringLength(200)]
        public string RoleId { get; set; }
        /// <summary>
        /// 备注信息
        /// </summary>
        /// <returns></returns>
        public string Description { get; set; }
        /// <summary>
        /// 加密字符串
        /// </summary>
        /// <returns></returns>
        public string Secret { get; set; }
        /// <summary>
        /// 加密字符串扩展
        /// </summary>
        /// <returns></returns>
        public string ExtensionSecret { get; set; }
        /// <summary>
        /// 首页地址
        /// </summary>
        public string HomePageURL { get; set; }

    }
}
