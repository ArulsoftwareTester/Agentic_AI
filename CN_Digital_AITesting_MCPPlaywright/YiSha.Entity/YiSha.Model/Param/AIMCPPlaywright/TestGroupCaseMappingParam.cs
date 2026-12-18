using System.Collections.Generic;
using YiSha.Util.Model;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-03-20 09:13
    /// 描 述：实体查询类
    /// </summary>
    public class TestGroupCaseMappingListParam : Pagination
    {
        public List<long> TestGroupIdList { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestGroupId { get; set; }
        public long? TestcaseId { get; set; }
        public int? Status { get; set; }
    }
}
