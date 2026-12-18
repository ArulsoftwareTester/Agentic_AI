using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-12 10:24
    /// 描 述：实体查询类
    /// </summary>
    public class LibraryListParam : Pagination
    {
        public string ProjectId { get; set; }
        public string Name { get; set; }
        /// <summary>
        /// 是否需要汇总信息
        /// </summary>
        public bool Summeryinfo { get; set; } = true;
    }
}
