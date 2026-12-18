using System;
using System.Collections.Generic;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    public class PreExecContext
    {
        public TestCaseRunHistoryEntity RunHistory { get; set; }
        public RouteDecision Route { get; set; }
        public string TestStepComplete { get; set; }
        public Dictionary<string, string> InputDIC { get; set; }
        public AIWorkFlowEntity WorkFlow { get; set; }
        public EnvironmentEntity Environment { get; set; }
        public AgentAccountSecretEntity AgentSecret { get; set; }
        public bool NeedsReStandardization { get; set; }
    }

    public class PostExecContext
    {
        public TestCaseRunHistoryEntity RunHistory { get; set; }
        public List<TestCaseRunResultEntity> RunResults { get; set; }
        public ResultDecision Result { get; set; }
        public TestCaseEntity TestCase { get; set; }
    }

    public class RouteDecision
    {
        public RouteType Type { get; set; }
        public HashSet<int> LockedStepNos { get; set; }
        public bool HasLockedSteps => LockedStepNos != null && LockedStepNos.Count > 0;
    }

    public enum RouteType
    {
        LockRoute,
        AIRoute,
        AIWithLockedRoute
    }

    public class ResultDecision
    {
        public bool IsFinish { get; set; }
        public bool IsSuccess { get; set; }
        public YiSha.Enum.AIMCPPlaywright.TestCaseRunResult RunResult { get; set; }
    }
}
