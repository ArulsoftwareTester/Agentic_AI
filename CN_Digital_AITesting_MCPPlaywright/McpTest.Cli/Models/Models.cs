namespace McpTest.Cli.Models;

public class CliTriggerRunRequest
{
    public long ProjectId { get; set; }
    public long EnvironmentId { get; set; }
    public string Modules { get; set; }
    public long? SuiteId { get; set; }
    public string TestCaseIds { get; set; }
    public string CallbackUrl { get; set; }
    public bool Headless { get; set; }
    
    public CiRunContext CiContext { get; set; }
    
    /// <summary>
    /// 触发类型：manual（手动触发）, ci（CI自动触发）
    /// </summary>
    public string TriggerType { get; set; }
}

public class CiRunContext
{
    public string CommitSha { get; set; }
    public string Branch { get; set; }
    public string BuildNumber { get; set; }
    public string PipelineName { get; set; }
    public string Platform { get; set; }
}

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

public class CliModuleModel
{
    public string Module { get; set; }
    public int LockedCaseCount { get; set; }
    public int TotalCaseCount { get; set; }
}

public class CliEnvironmentModel
{
    public long Id { get; set; }
    public string Name { get; set; }
    public bool IsDefault { get; set; }
    public string TargetServerUrl { get; set; }
}

public class CliSuiteModel
{
    public long Id { get; set; }
    public string Name { get; set; }
    public int TestCaseCount { get; set; }
    public string TestPhase { get; set; }
}

public class CliProjectModel
{
    public long Id { get; set; }
    public string Name { get; set; }
    public string Description { get; set; }
}

public class ApiResponse<T>
{
    public int Tag { get; set; }
    public string Message { get; set; }
    public T Data { get; set; }
    public int Total { get; set; }
}

public class LoginResponse
{
    public int Tag { get; set; }
    public string Message { get; set; }
    public LoginData Data { get; set; }
}

public class LoginData
{
    public string ApiToken { get; set; }
    public string UserName { get; set; }
    public string RealName { get; set; }
}
