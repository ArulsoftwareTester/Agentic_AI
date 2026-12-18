using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Model.Result.AIMCPPlaywright.SiteAware
{
    public class SiteAwareUpdateOutput
    {
        /// <summary>
        /// 项目Id
        /// </summary>
        public string ProjectId { get; set; }
        /// <summary>
        /// 环境ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        /// <summary>
        /// 环境名称
        /// </summary>
        public string EnvironmentName { get; set; }
        /// <summary>
        /// 最后更新时间
        /// </summary>
        public DateTime? LastUpdateTime { get; set; }
        /// <summary>
        /// SiteAware同步状态 0未开始1进行中2已完成
        /// </summary>
        public SiteAwareRunStatusEmun SiteAwareRunStatus { get; set; } = SiteAwareRunStatusEmun.NoStart;
        /// <summary>
        /// 备注信息
        /// </summary>
        /// <returns></returns>
        public string Description { get; set; }
        /// <summary>
        /// 首页地址
        /// </summary>
        public string HomePageURL { get; set; }
    }
}
