using System;
using System.Collections.Generic;
using YiSha.Model.APIInput.TestCase;
using YiSha.Util.Model;

namespace YiSha.Model.Result.AIMCPPlaywright.TestGroup
{
    public class TestGroupTestCaseResult : TData<List<TestCaseModel>>
    {
        /// <summary>
        /// 成功的用例数量
        /// </summary>
        public int SuccessCount { get; set; }

        /// <summary>
        /// 失败的用例数量
        /// </summary>
        public int FailureCount { get; set; }

        /// <summary>
        /// 未运行的用例数量
        /// </summary>
        public int NotRunCount { get; set; }

        /// <summary>
        /// P5.3: 已阻塞的用例数量（上游失败级联或 Deferred 超时）
        /// </summary>
        public int BlockedCount { get; set; }

        /// <summary>
        /// P5.3: 最近一次 batch run 的结束时间（用于前端 last run time 展示）
        /// </summary>
        public DateTime? LastRunTime { get; set; }
    }
}
