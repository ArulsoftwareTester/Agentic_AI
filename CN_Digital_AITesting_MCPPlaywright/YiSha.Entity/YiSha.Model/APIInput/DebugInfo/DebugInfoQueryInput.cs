using System.ComponentModel.DataAnnotations;

namespace YiSha.Model.APIInput.DebugInfo
{
    public class DebugInfoQueryInput
    {
        [Required]
        public long SuiteId { get; set; }

        public long? TestCaseId { get; set; }

        public int MaxLevel { get; set; } = 5;

        public bool IsAdmin { get; set; }

        public string RunGuid { get; set; }

        public int? TimeRangeDays { get; set; }
    }
}
