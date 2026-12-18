using System;
using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    public class CascadeUnlockResult
    {
        public int UnlockedCount { get; set; }
        public List<int> UnlockedStepNos { get; set; }
    }

    public class StepLockStatusResult
    {
        public bool AutoStepLock { get; set; }
        public bool IsLockQuery { get; set; }
        public int TotalStepCount { get; set; }
        public int LockedStepCount { get; set; }
        public List<StepLockInfo> LockedSteps { get; set; }
    }

    public class StepLockInfo
    {
        public int StepNo { get; set; }
        public string TestSteps { get; set; }
        public string TestScript { get; set; }
    }
}
