using System;
using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright.Cli
{
    public class CliBatchResultModel
    {
        public string BatchRunId { get; set; }
        public string Status { get; set; }
        public ResultSummary Summary { get; set; }
        public List<CaseResult> Cases { get; set; } = new();
        
        public string WebUrl { get; set; }
        public long? ProjectId { get; set; }
    }

    public class ResultSummary
    {
        public int Total { get; set; }
        public int Passed { get; set; }
        public int Failed { get; set; }
    }

    public class CaseResult
    {
        public string TestCaseId { get; set; }
        public string TestId { get; set; }
        public string TestName { get; set; }
        public string Module { get; set; }
        public string RunResult { get; set; }
        public DateTime? StartRunTime { get; set; }
        public DateTime? EndRunTime { get; set; }
        public int DurationSeconds { get; set; }
        public string IssueSummary { get; set; }
        
        public string WebUrl { get; set; }
        public string SuiteId { get; set; }
        public string CommitSha { get; set; }
        public string Branch { get; set; }
        public string Token { get; set; }
    }
}
