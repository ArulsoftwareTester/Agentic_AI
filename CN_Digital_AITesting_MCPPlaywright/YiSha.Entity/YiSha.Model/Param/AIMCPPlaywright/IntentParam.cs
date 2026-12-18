using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-03-26 10:28
    /// 描 述：实体查询类
    /// </summary>
    public class IntentListParam
    {
        /// <summary>
        /// 用例ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestcaseId { get; set; }
        /// <summary>
        /// 意图ID列表
        /// </summary>
        public List<long> IntentIds { get; set; }
    }
}
