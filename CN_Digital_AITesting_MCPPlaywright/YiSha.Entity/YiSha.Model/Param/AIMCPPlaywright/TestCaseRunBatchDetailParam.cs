using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-14 15:40
    /// 描 述：实体查询类
    /// </summary>
    public class TestCaseRunBatchDetailListParam
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long BatchId { get; set; }
        public long TestCaseId { get; set; }
    }
}
