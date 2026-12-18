using NPOI.SS.Formula.Functions;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.Result.AIMCPPlaywright.SuiteTestCaseDetai
{
    public class BatchRunReportModel
    {
        /// <summary>
        /// 运行时间
        /// </summary>
        public DateTime? RunTime { get; set; }

        /// <summary>
        /// 阶段
        /// </summary>
        public string? TestingPhase { get; set; }

        /// <summary>
        /// 环境
        /// </summary>
        public string? TestingEnvironment { get; set; }

        /// <summary>
        /// 环境地址
        /// </summar
        public string? TargetServerURL { get; set; }


        /// <summary>
        /// 部署站点版本
        /// </summar
        public string? SiteRepleaseVersion { get; set; }

        /// <summary>
        /// 并行运行时环境
        /// </summary>
        public string? ParallelRuntimeEnvironment { get; set; }

        /// <summary>
        /// 保留时间
        /// </summary>
        public int? RetentionTime { get; set; }


    }
}
