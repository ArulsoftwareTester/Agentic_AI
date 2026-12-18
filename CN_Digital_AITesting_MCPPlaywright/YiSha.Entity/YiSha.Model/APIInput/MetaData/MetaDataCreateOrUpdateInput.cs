using Newtonsoft.Json;
using YiSha.Util;
﻿namespace YiSha.Model.APIInput.MetaData
{
    public class MetaDataCreateOrUpdateInput
    {
        /// <summary>
        /// Id
        /// </summary>
        public string Id { get; set; }
        /// <summary>
        /// 测试集Id
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteEntityId { get; set; }
        /// <summary>
        /// 元数据名称
        /// </summary>
        public string Name { get; set; }
        /// <summary>
        /// 元数据值
        /// </summary>
        public string Value { get; set; }
    }
}
