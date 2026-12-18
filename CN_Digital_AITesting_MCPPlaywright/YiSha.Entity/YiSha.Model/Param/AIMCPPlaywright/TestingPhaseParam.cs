using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-01-29 16:13
    /// 描 述：实体查询类
    /// </summary>
    public class TestingPhaseListParam
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long? ProjectId { get; set; }
         public long? Id { get; set; }
    }
}
