using Newtonsoft.Json;
﻿using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-03-20 09:13
    /// 描 述：实体查询类
    /// </summary>
    public class TestGroupRunHistoryListParam
    {
        /// <summary>
        /// 运行状态
        /// </summary>
        public TestCaseRunStatus? RunStatus { get; set; }
        /// <summary>
        /// 运行结果
        /// </summary>
        public TestCaseRunResult? RunResult { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestGroupId { get; set; }
    }
}
