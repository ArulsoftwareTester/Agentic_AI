using Newtonsoft.Json;
using YiSha.Util;
﻿using System;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Model.APIInput.BatchSummary
{
    public class BatchSummaryModel
    { /// <summary>
      /// 批次ID
      /// </summary>
        public string Id { get; set; }

        /// <summary>
        /// 项目ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>
        /// 用户名
        /// </summary>
        public string UserName { get; set; }

        /// <summary>
        /// 状态
        /// </summary>
        public OptimizeBatchLogStatusEnum? Status { get; set; }

        /// <summary>
        /// 状态描述
        /// </summary>
        public string StatusDescription { get; set; }

        /// <summary>
        /// 已处理测试用例数
        /// </summary>
        public int ProcessedCount { get; set; }

        /// <summary>
        /// 总测试用例数
        /// </summary>
        public int TotalCount { get; set; }

        /// <summary>
        /// 上传时间
        /// </summary>
        public DateTime UploadTime { get; set; }

        /// <summary>
        /// 上传时间格式化字符串
        /// </summary>
        public string UploadTimeStr { get; set; }
        /// <summary>
        ///  是否应用到Library 1是，0否
        /// </summary>
        public int IsApply { get; set; }

        public string PreprocessingName { get; set; }
    }
}
