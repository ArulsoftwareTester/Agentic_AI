using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.APIInput.BatchRun
{    /// <summary>
     /// 测试员测试用例统计模型
     /// </summary>
    public class TesterTestCaseStatisticsModel
    {    /// <summary>
         /// 测试员姓名
         /// </summary>
        public string Tester { get; set; }

        /// <summary>
        /// 通过用例数
        /// </summary>
        public int PassCount { get; set; }

        /// <summary>
        /// 失败用例数
        /// </summary>
        public int FailCount { get; set; }

        /// <summary>
        /// 通过率
        /// </summary>
        public double PassRate { get; set; }
    }
}
