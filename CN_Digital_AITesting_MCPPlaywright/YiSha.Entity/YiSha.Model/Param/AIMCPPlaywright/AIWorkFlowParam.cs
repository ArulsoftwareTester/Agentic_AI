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
    /// 日 期：2025-05-22 09:54
    /// 描 述：实体查询类
    /// </summary>
    public class AIWorkFlowListParam
    {
        /// <summary>
        /// 名称
        /// </summary>
        public string Name { get; set; }
        /// <summary>
        /// 工作流类型
        /// </summary>
        public WorkFlowEnum? WorkFlowEnum { get; set; }
        /// <summary>
        /// 项目ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? ProjectId { get; set; }
    }
}
