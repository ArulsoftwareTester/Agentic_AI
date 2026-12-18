using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-09 13:58
    /// 描 述：实体查询类
    /// </summary>
    public class TestCasePreProcessListParam
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long FileUploadId { get; set; }
    }
}
