using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-03-31 16:19
    /// 描 述：实体查询类
    /// </summary>
    public class MCPToolTestCaseStepRelationshipListParam
    {

        [JsonConverter(typeof(StringJsonConverter))]
        public long MCPToolId { get; set; }
        public long TestCaseStepId { get; set; }
        public long EnvironmentId { get; set; }
        public long TestCaseId { get; set; }

    }
}
