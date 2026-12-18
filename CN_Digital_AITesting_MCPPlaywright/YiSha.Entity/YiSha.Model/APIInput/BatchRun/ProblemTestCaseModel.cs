using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.APIInput.BatchRun
{
    public class ProblemTestCaseModel
    {
        /// <summary>
        /// 测试用例ID
        /// </summary>
        public string TestCaseId { get; set; }

        /// <summary>
        /// 问题类别
        /// </summary>
        public string Category { get; set; }

        /// <summary>
        /// 问题摘要
        /// </summary>
        public string IssueSummary { get; set; }

        /// <summary>
        /// 测试用例名称
        /// </summary>
        public string TestCaseName { get; set; }

        /// <summary>
        /// 状态
        /// </summary>
        public string Status { get; set; }

        /// <summary>
        /// 运行结果
        /// </summary>
        public string RunResult { get; set; }

        /// <summary>
        /// 角色
        /// </summary>
        public string Role { get; set; }

        /// <summary>
        /// 运行时间
        /// </summary>
        public DateTime? Runtime { get; set; }

        /// <summary>
        /// 自动化/手动
        /// </summary>
        public string AutomationManual { get; set; }

        /// <summary>
        /// 请求解决
        /// </summary>
        public string RequestResolution { get; set; }
    }
}
