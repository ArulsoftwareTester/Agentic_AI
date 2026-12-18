using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-01-29 16:13
    /// 描 述：实体查询类
    /// </summary>
    public class BatchRunListParam
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long? ProjectId { get; set; }
        public long EnvironmentId { get; set; }
        public TestCaseRunStatus? RunStatus { get; set; }
        public long batchRunId { get; set; }
    }
}
