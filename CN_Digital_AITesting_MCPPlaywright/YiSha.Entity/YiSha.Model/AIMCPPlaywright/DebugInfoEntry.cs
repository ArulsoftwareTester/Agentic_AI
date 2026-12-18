using Newtonsoft.Json;
using System.Collections.Generic;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    public class DebugInfoEntry
    {
        public long Id { get; set; }

        public string Timestamp { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestCaseId { get; set; }

        public string TestCaseName { get; set; }

        public int? StepNo { get; set; }

        public string Category { get; set; }

        /// <summary>
        /// Severity: 0=Info, 1=Warn, 2=Error
        /// </summary>
        public int Severity { get; set; } = 2;

        public string Message { get; set; }

        public string Detail { get; set; }

        public string ExpectedValue { get; set; }

        public string ActualValue { get; set; }

        public string ProviderTestCaseName { get; set; }

        public int? ProviderStepNo { get; set; }

        public string Suggestion { get; set; }

        public string StackTrace { get; set; }

        /// <summary>
        /// 关联的 Run GUID，用于按执行实例聚合 DebugInfo。
        /// 基础设施崩溃事件通过此字段关联到具体的执行实例。
        /// </summary>
        public string RunGuid { get; set; }
    }
}
