namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Failure classification for automatic routing of failed cases.
    /// ENV: Environment/infrastructure failure (ERR_CONNECTION_REFUSED, etc.)
    /// TEST_DATA: Test data quality issue (invalid credentials, etc.)
    /// HARNESS: Harness-generated case logic issue (persistent element-not-found)
    /// NAVIGATION: SPA navigation failure (URL bounce-back, project context not set)
    /// EXEC: Execution capability issue (default for unmatched failures)
    /// NONE: Not yet classified (default for successful or pending runs)
    /// </summary>
    public enum FailureCategoryEnum
    {
        NONE = 0,
        ENV = 1,
        TEST_DATA = 2,
        HARNESS = 3,
        EXEC = 4,
        NAVIGATION = 5
    }
}
