using System;
using Newtonsoft.Json;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-11-11 15:13
    /// 描 述：环境信息实体类
    /// </summary>
    [Table("Environment")]
    public class EnvironmentEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 项目ID
        /// </summary>
        public long ProjectId { get; set; }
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
        /// <summary>
        /// 备注信息
        /// </summary>
        /// <returns></returns>
        public string Description { get; set; }
        /// <summary>
        /// 首页地址
        /// </summary>
        public string HomePageURL { get; set; }

    }
}
