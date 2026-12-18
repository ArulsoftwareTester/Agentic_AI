﻿using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-12-29 12:04
    /// 描 述：实体查询类
    /// </summary>
    public class OptimizeInsightListParam
    {
        /// <summary>
        /// CaseTemp ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long CaseTempId { get; set; }
    }
}
