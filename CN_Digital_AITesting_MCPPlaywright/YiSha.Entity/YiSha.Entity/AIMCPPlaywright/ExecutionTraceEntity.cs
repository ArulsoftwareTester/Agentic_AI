using Newtonsoft.Json;
using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("ExecutionTraceEntity")]
    public class ExecutionTraceEntity : BaseExtensionEntity
    {
        [MaxLength(50)]
        public string RunGuid { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }

        [MaxLength(100)]
        public string Phase { get; set; }

        [MaxLength(20)]
        public string Status { get; set; }

        public DateTime? StartTime { get; set; }

        public DateTime? EndTime { get; set; }

        public int? DurationMs { get; set; }

        public string InputSnapshot { get; set; }

        public string OutputSnapshot { get; set; }

        public string ErrorMessage { get; set; }

        [MaxLength(1000)]
        public string Suggestion { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long? ParentTraceId { get; set; }
    }
}
