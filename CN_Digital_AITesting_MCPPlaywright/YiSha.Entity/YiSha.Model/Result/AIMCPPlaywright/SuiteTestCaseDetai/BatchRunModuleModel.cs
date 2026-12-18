using Newtonsoft.Json;
using YiSha.Util;
﻿using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.Result.AIMCPPlaywright.SuiteTestCaseDetai
{
    public class BatchRunModuleModel
    {
        /// <summary>
        /// 批量跑批ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long BatchRunId { get; set; }
        /// <summary>
        /// BatchRunRelationShipid
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long Id { get; set; }
        /// <summary>
        /// 测试用户
        /// </summary>
        public string Tester { get; set; }
        /// <summary>
        /// Module
        /// </summary>
        public string Module { get; set; }
    }
}
