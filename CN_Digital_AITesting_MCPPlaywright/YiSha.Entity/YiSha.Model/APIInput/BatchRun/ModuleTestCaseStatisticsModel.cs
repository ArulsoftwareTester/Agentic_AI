using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.APIInput.BatchRun
{   /// <summary>
    /// 模块测试用例统计模型
    /// </summary>
    public class ModuleTestCaseStatisticsModel
    {  /// <summary>
       /// 模块名称
       /// </summary>
        public string Module { get; set; }

        /// <summary>
        /// 总用例数
        /// </summary>
        public int TotalCount { get; set; }

        /// <summary>
        /// 失败用例数
        /// </summary>
        public int FailCount { get; set; }
    }
}
