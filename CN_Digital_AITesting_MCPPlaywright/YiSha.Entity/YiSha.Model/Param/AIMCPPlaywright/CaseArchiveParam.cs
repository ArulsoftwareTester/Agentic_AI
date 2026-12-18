using Newtonsoft.Json;
﻿﻿﻿﻿using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-12-29 11:06
    /// 描 述：实体查询类
    /// </summary>
    public class CaseArchiveListParam : Pagination
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long FileUploadId { get; set; }
        public long? OptimizeBatchLogId { get; set; }
        public string? testCaseId { get; set; }
        public string TestcaseName { get; set; }
        public string TestStep { get; set; }
        public string Module { get; set; }
        public string Role { get; set; }
        public string Priority { get; set; }
    }
}
