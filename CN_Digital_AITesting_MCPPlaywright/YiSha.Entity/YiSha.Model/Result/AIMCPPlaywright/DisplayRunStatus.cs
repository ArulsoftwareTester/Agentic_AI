using System;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    public class DisplayRunStatus
    {
        public long TestCaseId { get; set; }
        public long? Id { get; set; }
        public long EnvironmentId { get; set; }
        public int RunResult { get; set; }
        public int RunStatus { get; set; }
        public bool IsLockQuery { get; set; }
        public bool IsMonitor { get; set; }
        public DateTime? StartRunTime { get; set; }
        public DateTime? EndRunTime { get; set; }
        public string RunGuid { get; set; }
        public int? ScreenName { get; set; }
        public string TestStepComplete { get; set; }
        public string PostResult { get; set; }
        public DateTime? BaseCreateTime { get; set; }
    }
}