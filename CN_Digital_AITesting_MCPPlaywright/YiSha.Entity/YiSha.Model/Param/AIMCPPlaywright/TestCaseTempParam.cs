using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-10-22 14:23
    /// 描 述：实体查询类
    /// </summary>
    public class TestCaseTempListParam
    {
        public List<TestCaseRunStatus> RunStatuList { get; set; }
        public TestCaseRunStatus? RunStatus { get; set; }
    }
}
