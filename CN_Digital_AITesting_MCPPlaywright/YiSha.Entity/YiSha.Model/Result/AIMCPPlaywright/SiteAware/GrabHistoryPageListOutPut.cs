using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Model.Result.AIMCPPlaywright.SiteAware
{
    public class GrabHistoryPageListOutPut
    {
        /// <summary>
        /// 环境名称
        /// </summary>
        public string EnvironmentName { get; set; }
        /// <summary>
        /// 账号名称
        /// </summary>
        public string Account { get; set; }
        /// <summary>
        /// 数量
        /// </summary>
        public long? CrawledQuantity { get; set; }
        /// <summary>
        /// 创建时间
        /// </summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        [Description("创建时间")]
        public DateTime? BaseCreateTime { get; set; }
        /// <summary>
        /// SiteAware同步状态
        /// </summary>
        public SiteAwareRunStatusEmun SiteAwareRunStatus { get; set; }
    }
}
