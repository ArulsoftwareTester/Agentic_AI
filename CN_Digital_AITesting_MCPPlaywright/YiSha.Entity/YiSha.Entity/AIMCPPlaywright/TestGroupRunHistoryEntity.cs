using Microsoft.Extensions.Hosting;
using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations.Schema;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestGroupRunHistoryEntity")]
    public class TestGroupRunHistoryEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 测试组ID
        /// </summary>
        public long TestGroupId { get; set; }
        /// <summary>
        /// 项目ID
        /// </summary>
        public long ProjectId { get; set; }
        /// <summary>
        /// 环境ID
        /// </summary>
        public long EnvironmentId { get; set; }
        /// <summary>
        /// RunGuid
        /// </summary>
        public string RunGuid { get; set; }
        /// <summary>
        /// 运行状态
        /// </summary>
        public TestCaseRunStatus RunStatus { get; set; } = TestCaseRunStatus.NoRun;
        /// <summary>
        /// 运行结果
        /// </summary>
        public TestCaseRunResult RunResult { get; set; }
        /// <summary>
        /// 运行开始时间
        /// </summary>
        public DateTime? StartRunTime { get; set; }
        /// <summary>
        /// 运行结束时间
        /// </summary>
        public DateTime? EndRunTime { get; set; }
        /// <summary>
        /// 总用例数
        /// </summary>
        public int TotalCaseCount { get; set; }
        /// <summary>
        /// 当前执行序号
        /// </summary>
        public int CurrentSortOrder { get; set; }
        /// <summary>
        /// 运行失败数
        /// </summary>
        public int ContinueOnFailure { get; set; }
    }
}
