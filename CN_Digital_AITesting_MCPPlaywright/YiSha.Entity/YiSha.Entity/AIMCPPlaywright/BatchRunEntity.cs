using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;
using Newtonsoft.Json;
using YiSha.Util;
namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("BatchRunEntity")]
    public class BatchRunEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 项目Id
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        /// <summary>
        /// 并行运行环境
        /// </summary>
        public int ParallelRuntimeEnvironment { get; set; }
        /// <summary>
        /// 保留时间
        /// </summary>
        public int RetentionTime { get; set; }

        /// <summary>
        /// 环境Id
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        /// <summary>
        /// 测试阶段
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestingPhase { get; set; }
        /// <summary>
        /// 站点版本
        /// </summary>
        public string SiteRepleaseVersion { get; set; }
        /// <summary>
        /// Batch 运行状态, 创建时默认未运行
        /// </summary>
        public TestCaseRunStatus RunStatus { get; set; } = TestCaseRunStatus.NoRun;
        
        /// <summary>
        /// 用户勾选的测试用例 ID 列表，多个 ID 用逗号分隔
        /// </summary>
        public string SelectedTestCaseIds { get; set; }

        /// <summary>
        /// Webhook callback URL for batch run completion notification
        /// </summary>
        [MaxLength(500)]
        public string CallbackUrl { get; set; }
        public string CiContextJson { get; set; }
    }
}
