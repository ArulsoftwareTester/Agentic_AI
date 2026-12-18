using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using System.Drawing.Printing;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-11-13 16:52
    /// 描 述：实体查询类
    /// </summary>
    public class TerminologyListParam: Pagination
    {
        public MCPToolEnum? MCPTool { get; set; }
        public string Word { get; set; }
        public string ProjectId { get; set; }
        public List<char> FirstCharList { get; set; }
        public bool? isIntent { get; set; }
    }
}
