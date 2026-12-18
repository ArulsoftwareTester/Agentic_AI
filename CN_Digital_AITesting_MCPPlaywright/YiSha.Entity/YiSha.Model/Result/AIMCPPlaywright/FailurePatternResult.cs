using System;
using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    public class FailurePatternGroup
    {
        public string PatternId { get; set; }
        public string Category { get; set; }
        public string Description { get; set; }
        public int FailureCount { get; set; }
        public double Percentage { get; set; }
        public List<FailurePatternSample> SampleFailures { get; set; } = new();
    }

    public class FailurePatternSample
    {
        public long TestCaseId { get; set; }
        public string TestName { get; set; }
        public string IssueSummary { get; set; }
        public DateTime? BaseCreateTime { get; set; }
    }
}
