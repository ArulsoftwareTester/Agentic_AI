using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-13 12:51
    /// 描 述：实体查询类
    /// </summary>
    public class LibraryTestCaseListParam
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long LibraryId { get; set; }
        public List<long> LibraryTestCaseIds { get; set; }
    }
}
