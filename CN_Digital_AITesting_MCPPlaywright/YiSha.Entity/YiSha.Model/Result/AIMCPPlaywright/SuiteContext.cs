using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.Entity.Result.AIMCPPlaywright
{
    public class SuiteContext
    {
        public long SuiteId { get; }
        public long TestCaseId { get; }
        public long EnvironmentId { get; }
        public string RunGuid { get; }

        public SuiteContext(long suiteId, long testCaseId, long environmentId, string runGuid)
        {
            SuiteId = suiteId;
            TestCaseId = testCaseId;
            EnvironmentId = environmentId;
            RunGuid = runGuid ?? string.Empty;
        }

        public static SuiteContext FromRunHistory(TestCaseRunHistoryEntity runHistory)
        {
            if (runHistory == null)
                throw new System.ArgumentNullException(nameof(runHistory));
            return new SuiteContext(
                runHistory.SuiteId,
                runHistory.TestCaseId,
                runHistory.EnvironmentId,
                runHistory.RunGuid);
        }

        public bool HasSuiteId => SuiteId > 0;
    }
}
