using Newtonsoft.Json;
using YiSha.Util;
﻿using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    public class SiteAwareSyncLogListParam
    {

        /// <summary>
        ///   环境ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        /// <summary>
        /// 项目ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        /// <summary>
        /// 备注信息
        /// </summary>
        /// <returns></returns>
        [StringLength(1000)]
        public string Description { get; set; }
        /// <summary>
        /// SiteAware同步状态
        /// </summary>
        public SiteAwareRunStatusEmun? SiteAwareRunStatus { get; set; }
    }
}
