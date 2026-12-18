using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-03-26 10:29
    /// 描 述：实体查询类
    /// </summary>
    public class IntentMappingListParam
    {
        /// <summary>
        /// 意图ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? IntentId { get; set; }
    }
}
