using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    public class GrabHistoryListParam : Pagination
    {
        /// <summary>
        /// 项目Id
        /// </summary>
        public string ProjectId { get; set; }
        /// <summary>
        /// 环境ID
        /// </summary>
        public string EnvironmentId { get; set; }
        /// <summary>
        /// SiteAware同步状态
        /// </summary>
        public SiteAwareRunStatusEmun? SiteAwareRunStatus { get; set; }
    }
}
