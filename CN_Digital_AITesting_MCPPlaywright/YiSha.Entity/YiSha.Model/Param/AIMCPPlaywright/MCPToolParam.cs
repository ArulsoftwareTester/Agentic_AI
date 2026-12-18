using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-03-31 16:21
    /// 描 述：实体查询类
    /// </summary>
    public class MCPToolListParam
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long? MCPServerId { get; set; }
        public string ToolName { get; set; }
    }
}
