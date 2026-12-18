using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-14 15:40
    /// 描 述：实体查询类
    /// </summary>
    public class TestCaseRunBatchListParam: Pagination
    {
        public string SuitId { get; set; }
    }
}
