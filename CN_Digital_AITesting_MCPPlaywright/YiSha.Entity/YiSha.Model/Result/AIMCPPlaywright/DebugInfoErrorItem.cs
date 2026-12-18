namespace YiSha.Model.Result.AIMCPPlaywright
{
    /// <summary>
    /// Structured error item extracted from DebugInfo for AI analysis display.
    /// </summary>
    public class DebugInfoErrorItem
    {
        public int StepNo { get; set; }
        public string Category { get; set; }
        public string Severity { get; set; }
        public string Message { get; set; }
        public string Detail { get; set; }
        public string Suggestion { get; set; }
        public string ExpectedValue { get; set; }
        public string ActualValue { get; set; }
        public string ExecutionSource { get; set; }
        public string Phase { get; set; }
        public string StackTrace { get; set; }
        public string RunGuid { get; set; }
    }
}
