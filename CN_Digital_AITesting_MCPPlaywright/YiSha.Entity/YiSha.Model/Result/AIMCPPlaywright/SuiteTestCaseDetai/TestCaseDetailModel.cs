using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.Result.AIMCPPlaywright.SuiteTestCaseDetai
{
    /// <summary>
    /// 套件关联测试用例详情返回模型（独立模型）
    /// </summary>
    public class TestCaseDetailModel
    {
        public string TestCaseEntityId { get; set; }

        /// <summary>
        /// 测试用例ID
        /// </summary>
        public string TestCaseId { get; set; }

        /// <summary>
        /// 测试用例描述
        /// </summary>
        public string Summary { get; set; }

        /// <summary>
        /// 测试用例名称
        /// </summary>
        public string TestCaseName { get; set; }

        /// <summary>
        /// 角色ID
        /// </summary>
        public string Role { get; set; }

        /// <summary>
        /// 请求分辨率
        /// </summary>
        public string Requestresolution { get; set; }

        /// <summary>
        /// 是否自动化
        /// </summary>
        public bool IsAutomation { get; set; }

        /// <summary>
        /// 运行结果
        /// </summary>
        public int RunResult { get; set; }

        /// <summary>
        /// 运行状态
        /// </summary>
        public int Status { get; set; }

        /// <summary>
        /// 运行时间
        /// </summary>
        public DateTime? RunTime { get; set; }


        /// <summary>
        /// 运行问题
        /// </summary>
        public string? ProblemsResult { get; set; }

        /// <summary>
        /// 问题类别
        /// </summary>
        public string? ProblemCategory { get; set; }

        /// <summary>
        /// 所属套件ID
        /// </summary>
        // public string SuiteId { get; set; }

        /// <summary>
        /// 所属套件名称
        /// </summary>
        public string SuiteName { get; set; }

        /// <summary>
        /// 测试员
        /// </summary>
        public string Tester { get; set; }

        /// <summary>
        /// 测试员
        /// </summary>
        public string Module { get; set; }
    }
}
