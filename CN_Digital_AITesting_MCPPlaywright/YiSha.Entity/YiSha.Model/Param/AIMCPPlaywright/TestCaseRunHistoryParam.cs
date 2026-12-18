using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    public class TestCaseRunHistoryParam
    {
        /// <summary>
        /// TestCaseEntity表的ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestCaseId { get; set; }
        /// <summary>
        /// TestCaseEntity表的ID列表
        /// </summary>
        public List<long> TestCaseIdList { get; set; }
        /// <summary>
        /// 环境Id
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        /// <summary>
        /// 环境Id列表
        /// </summary>
        public List<long>? EnvironmentIds { get; set; }

        public string ProjectId { get; set; }
        public bool IsLockQuery { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }

        public List<TestCaseRunStatus> RunStatus { get; set; }

        /// <summary>
        /// Deferred 原因筛选（可选）。
        /// - "Dependency" / null: 等待上游变量（TestCaseDependencyEdge）
        /// - "LoginMutex": 等待同 LoginKey 前序完成（TestCaseLoginMutexChain）
        /// </summary>
        public string DeferredReason { get; set; }
    }
}
