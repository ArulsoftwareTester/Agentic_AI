using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.APIInput.BatchRun
{
    public class BatchRunStatisticsModel
    {
        /// <summary>
        /// 批次ID
        /// </summary>
        public string BatchRunId { get; set; }
        /// <summary>
        /// Case总数
        /// </summary>
        public int TotalCaseCount { get; set; }
        /// <summary>
        /// 成功的Case数量
        /// </summary>
        public int SuccessCaseCount { get; set; }
        /// <summary>
        /// 失败的Case数量
        /// </summary>
        public int FailedCaseCount { get; set; }
        /// <summary>
        /// 达成率
        /// </summary>
        public decimal SuccessRate { get; set; }
        /// <summary>
        /// 批次创建时间
        /// </summary>
        public DateTime CreateTime { get; set; }
        /// <summary>
        /// RequestResolution汇总
        /// </summary>
        public int RequestResolutionCount { get; set; }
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
        /// 测试阶段名称
        /// </summary>
        public string TestingPhase { get; set; }
        /// <summary>
        /// 站点版本
        /// </summary>
        public string SiteRepleaseVersion { get; set; }
        /// <summary>
        /// 运行状态
        /// </summary>
        public int RunStatus { get; set; }
    }
}
