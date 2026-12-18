using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// SiteAware入参
    /// </summary>
    public class SiteAwareParam
    {
        /// <summary>
        /// 抓哪一层，初始 0
        /// </summary>
        public int level { get; set; } = 0;
        /// <summary>
        /// 项目Id
        /// </summary>
        public string ProjectId { get; set; }
        /// <summary>
        /// 环境ID
        /// </summary>
        public string EnvironmentId { get; set; }
    }
}
