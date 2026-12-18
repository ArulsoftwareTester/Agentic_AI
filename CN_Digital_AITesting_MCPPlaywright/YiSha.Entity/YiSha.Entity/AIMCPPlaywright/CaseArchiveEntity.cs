using System;
using Newtonsoft.Json;
using System.ComponentModel;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-12-29 11:06
    /// 描 述：实体类
    /// </summary>
    [Table("CaseArchiveEntity")]
    public class CaseArchiveEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 
        /// </summary>
        /// <returns></returns>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? ProjectId { get; set; }
        /// <summary>
        /// 
        /// </summary>
        /// <returns></returns>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? FileUploadId { get; set; }
        /// <summary>
        /// 测试案例ID
        /// </summary>
        /// <returns></returns>
        [Description("测试案例ID")]
        [MaxLength(100)]
        public string TestId { get; set; }
        /// <summary>
        /// 测试案例名称
        /// </summary>
        /// <returns></returns>
        [Description("测试案例名称")]
        [MaxLength(500)]
        public string TestName { get; set; }
        /// <summary>
        /// 测试案例步骤
        /// </summary>
        /// <returns></returns>
        [Description("测试案例步骤")]
        public string TestCaseDetail { get; set; }
        /// <summary>
        /// 模块
        /// </summary>
        /// <returns></returns>
        [Description("模块")]
        [MaxLength(200)]
        public string Module { get; set; }
        /// <summary>
        /// 优先级
        /// </summary>
        /// <returns></returns>
        [Description("优先级")]
        public int? Priority { get; set; }
        /// <summary>
        /// 状态
        /// </summary>
        /// <returns></returns>
        public string Status { get; set; }
        /// <summary>
        /// 期望结果
        /// </summary>
        /// <returns></returns>
        [Description("期望结果")]
        public string ExpectedResult { get; set; }
        /// <summary>
        /// 前置条件
        /// </summary>
        /// <returns></returns>
        [Description("前置条件")]
        public string Preconditions { get; set; }
        /// <summary>
        /// 角色ID
        /// </summary>
        /// <returns></returns>
        [Description("角色")]
        public string RoleId { get; set; }

        /// <summary>
        /// MD5值
        /// </summary>
        /// <returns></returns>
        [MaxLength(50)]
        public string MD5 { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long OptimizeBatchLogId { get; set; }

        /// <summary>
        /// Structured test steps (Base64-encoded JSON of TestStepEntity)
        /// </summary>
        [Description("Structured test steps")]
        public string TestStepComplete { get; set; }
    }
}
