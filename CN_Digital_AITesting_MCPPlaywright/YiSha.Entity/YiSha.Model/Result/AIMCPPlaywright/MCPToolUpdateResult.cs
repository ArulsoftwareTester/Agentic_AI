using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    public class AffectedTestCaseInfo
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        public string TestName { get; set; }
        public List<int> AffectedStepNos { get; set; }
        public bool IsStepLocked { get; set; }
    }

    public class SelectiveUnlockResult
    {
        public int UnlockedTestCaseCount { get; set; }
        public int UnlockedStepCount { get; set; }
        public List<TestCaseUnlockDetail> Details { get; set; }
    }

    public class TestCaseUnlockDetail
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        public List<int> UnlockedStepNos { get; set; }
    }
}
