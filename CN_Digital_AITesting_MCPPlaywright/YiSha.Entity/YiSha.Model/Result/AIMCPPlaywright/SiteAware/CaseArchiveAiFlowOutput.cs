using Newtonsoft.Json;
using YiSha.Util;
﻿using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.Result.AIMCPPlaywright.SiteAware
{
    /// <summary>
    /// CaseArchive返回实体
    /// </summary>
    public class CaseArchiveAiFlowOutput
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long CaseTempId { get; set; }
        public List<Casetemp> CaseTemps { get; set; }
        public Optimizeinsight OptimizeInsight { get; set; }
    }

    public class Optimizeinsight
    {
        public string Problem { get; set; }
        public string Optimization { get; set; }
        public string QualityInspection { get; set; }
    }

    public class Casetemp
    {
        /// <summary>
        /// Role
        /// </summary>
        public string Role { get; set; }
        public string TestCaseDetail { get; set; }
    }
}
