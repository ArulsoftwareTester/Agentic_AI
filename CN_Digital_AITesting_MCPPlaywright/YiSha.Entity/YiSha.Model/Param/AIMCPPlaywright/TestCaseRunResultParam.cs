using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-12 10:04
    /// 描 述：实体查询类
    /// </summary>
    public class TestCaseRunResultListParam
    {
        public string RunGuid { get; set; }
        /// <summary>
        /// 逻辑运行标识：按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定不变。
        /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
        /// 前端查询、locked step GenPhase 保留等"用例身份"场景使用此字段。
        /// </summary>
        public string LogicalRunGuid { get; set; }
        /// <summary>
        /// 环境Id
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        /// <summary>
        /// SuiteId (scope filter for GetPreviousRunData)
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }
        /// <summary>
        /// 测试用例Id
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
    }
}
