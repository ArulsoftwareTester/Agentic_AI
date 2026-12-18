using System;
using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright.Cli
{
    public class CliBatchStatusModel
    {
        public string BatchRunId { get; set; }
        public string Status { get; set; }
        public int TotalCases { get; set; }
        public int FinishedCases { get; set; }
        public int PassedCases { get; set; }
        public int FailedCases { get; set; }
        public int QueuedCases { get; set; }
        public int RunningCases { get; set; }
        public int CancelledCases { get; set; }
        public DateTime? StartTime { get; set; }
        public int ElapsedSeconds { get; set; }
        public List<ModuleStatus> Modules { get; set; } = new();
        
        public string WebUrl { get; set; }
        public long? ProjectId { get; set; }
    }

    public class ModuleStatus
    {
        public string Module { get; set; }
        public int Total { get; set; }
        public int Passed { get; set; }
        public int Failed { get; set; }
        public int Pending { get; set; }
    }
}
