using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-02-03 10:37
    /// 描 述：实体查询类
    /// </summary>
    public class BatchRunRelationShipListParam
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long? BatchRunId { get; set; }
        public string Module { get; set; }
        public string Tester { get; set; }
    }
}
