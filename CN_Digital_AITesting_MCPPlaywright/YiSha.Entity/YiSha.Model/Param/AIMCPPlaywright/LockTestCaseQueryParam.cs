using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-26 14:08
    /// 描 述：实体查询类
    /// </summary>
    public class LockTestCaseQueryListParam
    {
        public string RunGuid { get; set; }

        /// <summary>
        /// 逻辑运行标识：按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定不变。
        /// 用于跨 run 查询同一逻辑身份的 Lock 记录（与 RunHistory/RunResult.LogicalRunGuid 对齐）。
        /// </summary>
        public string LogicalRunGuid { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }

        public string TestScript { get; set; }
        /// <summary>
        /// 环境Id
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }
    }
}
