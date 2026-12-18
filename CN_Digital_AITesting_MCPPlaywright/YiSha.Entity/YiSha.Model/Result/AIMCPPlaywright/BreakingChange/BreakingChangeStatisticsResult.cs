using Microsoft.AspNetCore.Http.HttpResults;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.Result.AIMCPPlaywright.BreakingChange
{
    /// <summary>
    /// BreakingChange统计结果返回实体类
    /// </summary>
    public class BreakingChangeStatisticsResult
    {
        /// <summary>
        /// Total breaking change impacted test cases:
        /// </summary>
        public int TotalBreakingChangeImpactedTestCases { get; set; }
        /// <summary>
        /// New Created Test Cases
        /// </summary>
        public int NewCreatedTestCases { get; set; }
        /// <summary>
        /// Updated Test Cases
        /// </summary>
        public int UpdatedTestCases { get; set; }
        /// <summary>
        /// Deleted Test Cases
        /// </summary>
        public int DeletedTestCases { get; set; }
    }
}
