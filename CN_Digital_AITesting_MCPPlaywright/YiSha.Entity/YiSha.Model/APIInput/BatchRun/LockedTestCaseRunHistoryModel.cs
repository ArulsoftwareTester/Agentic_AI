using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations;
using System.Linq;
using System.Text;
using System.Text.Json.Serialization;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Model.APIInput.BatchRun
{
    public class LockedTestCaseRunHistoryModel
    {
        /// <summary>
        /// Id
        /// </summary>
        public string Id { get; set; }
        /// <summary>
        /// 测试ID
        /// </summary>
        public string TestId { get; set; }

        /// <summary>
        /// 测试名称
        /// </summary>
        public string TestName { get; set; }
        public string TestCaseDetail { get; set; }
        [MaxLength(200)]

        public int Priority { get; set; }
        public string Status { get; set; }
        public string ExpectedResult { get; set; }
        public string ActualResult { get; set; }
        /// <summary>
        /// 模块
        /// </summary>
        public string Module { get; set; }

        /// <summary>
        /// 运行结果
        /// </summary>
        public int? RunResult { get; set; }

        /// <summary>
        /// 运行状态
        /// </summary>
        public int? RunStatus { get; set; }

        /// <summary>
        /// 环境ID
        /// </summary>
        public string EnvironmentId { get; set; }

        /// <summary>
        /// 运行时间
        /// </summary>
        public DateTime? RunTime { get; set; }
        public string RoleId { get; set; }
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
        /// <summary>
        /// 前置条件
        /// </summary>
        public string Preconditions { get; set; }
        /// <summary>
        /// TestCaseEntity表的ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }

        /// <summary>
        /// 0- 日常调试或运行单个多个测试用例 
        /// 4- 批量运行测试用例
        /// </summary>
        public ScreenNameEnum ScreenName { get; set; }

        public string IssueSummary { get; set; }
        public string ProblemCategory { get; set; }
    }
}
