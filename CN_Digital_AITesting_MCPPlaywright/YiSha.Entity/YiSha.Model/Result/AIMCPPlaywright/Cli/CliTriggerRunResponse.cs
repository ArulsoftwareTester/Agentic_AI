using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright.Cli
{
    public class CliTriggerRunResponse
    {
        public string BatchRunId { get; set; }
        public int TotalCases { get; set; }
        public int QueuedCases { get; set; }
        public int RejectedCases { get; set; }
        public List<RejectedDetail> RejectedDetails { get; set; } = new();
    }

    public class RejectedDetail
    {
        public string TestCaseId { get; set; }
        public string TestName { get; set; }
        public string Reason { get; set; }
    }
}
