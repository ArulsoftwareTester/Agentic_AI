using Newtonsoft.Json;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("DebugInfoEntity")]
    public class DebugInfoEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestCaseId { get; set; }

        [MaxLength(1000)]
        public string TestCaseName { get; set; }

        public int? StepNo { get; set; }

        public int Category { get; set; }

        /// <summary>
        /// Severity: 0=Info, 1=Warn, 2=Error. Frontend defaults to showing only Error; AI analysis sees all.
        /// </summary>
        public int Severity { get; set; } = 2;

        [MaxLength(1000)]
        public string Message { get; set; }

        [MaxLength(2000)]
        public string Detail { get; set; }

        [MaxLength(1000)]
        public string ExpectedValue { get; set; }

        [MaxLength(1000)]
        public string ActualValue { get; set; }

        [MaxLength(1000)]
        public string ProviderTestCaseName { get; set; }

        public int? ProviderStepNo { get; set; }

        [MaxLength(1000)]
        public string Suggestion { get; set; }

        public string StackTrace { get; set; }

        [MaxLength(50)]
        public string RunGuid { get; set; }

        public bool IsRead { get; set; }
    }
}
