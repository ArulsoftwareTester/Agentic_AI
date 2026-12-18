using Newtonsoft.Json;
using YiSha.Util;
﻿using System.Collections.Generic;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-12-29 12:03
    /// 描 述：实体查询类
    /// </summary>
    public class CaseTempListParam : Pagination
    {
        /// <summary>
        /// 批次ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? OptimizeBatchLogId { get; set; }

        /// <summary>
        /// 状态
        /// </summary>
        public CaseTempStatusEnum? Status { get; set; }

        /// <summary>
        /// 状态列表
        /// </summary>
        public List<CaseTempStatusEnum> StatusList { get; set; }
        /// <summary>
        ///查询原始数据或者预处理数据 1：原始数据 2：预处理数据
        /// </summary>
        public int IsTestCases { get; set; }

        public string? testCaseId { get; set; }
        public string TestcaseName { get; set; }
        public string TestStep { get; set; }
        public string Module { get; set; }
        public string Role { get; set; }
        public string Priority { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long? CaseArchiveId { get; set; }

    }
}
