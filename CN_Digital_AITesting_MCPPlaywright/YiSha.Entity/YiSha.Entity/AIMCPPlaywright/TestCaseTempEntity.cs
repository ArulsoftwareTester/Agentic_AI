using Newtonsoft.Json;
using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestCaseTempEntity")]
    public class TestCaseTempEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long AccountId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long LibraryId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long FileUploadId { get; set; }
        /// <summary>
        ///版本
        /// </summary>
        public string ReleaseVersion { get; set; }
        [MaxLength(100)]
        public string TestId { get; set; }
        [MaxLength(200)]
        public string TestName { get; set; }
        public string TestCaseDetail { get; set; }
        [MaxLength(200)]
        public string Module { get; set; }
        public int Priority { get; set; }
        public string Status { get; set; }
        public string ExpectedResult { get; set; }
        public string ActualResult { get; set; }
        public TestCaseRunResult RunResult { get; set; }
        public TestCaseRunStatus RunStatus { get; set; } = TestCaseRunStatus.NoRun;
        [MaxLength(50)]
        public string RunGuid { get; set; }
        public string PostResult { get; set; }
        /// <summary>
        /// 是否锁定了代码 1-锁定 0 未锁定
        /// </summary>
        public bool IsLockQuery { get; set; } = false;
        [MaxLength(50)]
        public string MD5 { get; set; }
        /// <summary>
        /// 是否是监视模式
        /// </summary>
        public bool IsMonitor { get; set; } = false;
        /// <summary>
        /// 开始运行时间
        /// </summary>
        public DateTime? StartRunTime { get; set; }
        /// <summary>
        /// 结束运行时间
        /// </summary>
        public DateTime? EndRunTime { get; set; }
        /// <summary>
        /// 标签
        /// </summary>
        [MaxLength(200)]
        public string? Tag { get; set; }

        public string TestStepComplete { get; set; }
        ///// <summary>
        /// 测试阶段
        /// </summary>
        public string TestPhase { get; set; }
       
        public long BrckingChangeId { get; set; }
    }
}