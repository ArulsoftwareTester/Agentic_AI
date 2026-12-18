using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-16 13:38
    /// 描 述：实体查询类
    /// </summary>
    public class TestCaseCurrentRunningListParam
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        public long EnvironmentId { get; set; }
        public ScreenNameEnum? ScreenName { get; set; }
        public long ProjectId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }
    }
}
