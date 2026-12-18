using System.ComponentModel;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;
using Newtonsoft.Json;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestCasePreProcessEntity")]
    public class TestCasePreProcessEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long FileUploadId { get; set; }
        [Description("测试案例ID")]
        [MaxLength(100)]
        public string TestId { get; set; }
        [Description("测试案例名称")]
        [MaxLength(500)]
        public string TestName { get; set; }
        [Description("模块")]
        [MaxLength(200)]
        public string Module { get; set; }
        [Description("测试案例步骤")]
        public string TestCaseDetail { get; set; }
        public string Status { get; set; }
        [Description("期望结果")]
        public string ExpectedResult { get; set; }
        [MaxLength(50)]
        public string MD5 { get; set; }
        [Description("前置条件")]
        public string Preconditions { get; set; }
        [Description("角色")]
        public string Role { get; set; }
        /// <summary>
        /// 是否重复
        /// </summary>
        public bool IsRepeated { get; set; } = false;
        [Description("优先级")]
        public int Priority { get; set; }
    }
}
