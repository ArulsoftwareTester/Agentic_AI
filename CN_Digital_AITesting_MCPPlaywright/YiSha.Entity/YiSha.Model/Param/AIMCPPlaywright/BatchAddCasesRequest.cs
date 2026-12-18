using Newtonsoft.Json;
using YiSha.Util;
﻿using System.Collections.Generic;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 批量添加用例请求
    /// </summary>
    public class BatchAddCasesRequest
    {
        /// <summary>
        /// 用例列表
        /// </summary>
        public List<TestCaseEntity> Cases { get; set; }

        /// <summary>
        /// 环境ID（可选）
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? EnvironmentId { get; set; }

        /// <summary>
        /// 套件ID（可选）
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? SuiteId { get; set; }
    }
}
