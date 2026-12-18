using Newtonsoft.Json;
using YiSha.Util;
﻿using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;

namespace YiSha.Model.APIInput.Suite
{
    public class TestCaseCreateOrUpdateInput
    {
        /// <summary>
        /// 主键id
        /// </summary>
        public string Id { get; set; }
        /// <summary>
        /// SuiteId
        /// </summary>
        public string SuiteId { get; set; }
        /// <summary>
        /// P-Fix-TripleQuery: EnvironmentId for (TestCaseId, EnvironmentId, SuiteId) triple
        /// query to locate the exact RunHistory record to update.
        /// </summary>
        public string EnvironmentId { get; set; }
        public string TestId { get; set; }
        /// <summary>
        ///  Test Case Name
        /// </summary>
        public string TestName { get; set; }
        /// <summary>
        /// Module
        /// </summary>
        public string Module { get; set; }
        /// <summary>
        /// Priority
        /// </summary>
        public int Priority { get; set; }
        public string Status { get; set; }
        public string ExpectedResult { get; set; }
        public string ActualResult { get; set; }
        public string PostResult { get; set; }
        public string TestCaseDetail { get; set; }
        public string? Tag { get; set; }
        public string TestPhase { get; set; }
        public string Type { get; set; }
        public string Preconditions { get; set; }
        public string Role { get; set; }
        public string LibraryId { get; set; }
        public string breakingId { get; set; }
        /// <summary>
        /// 请求解决
        /// </summary>
        public string Requestresolution { get; set; }
        /// <summary>
        /// 是否自动化0手动Manual，1自动Automation
        /// </summary>
        public int IsAutomation { get; set; } = 1;
        public int NewCreate { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        public string Steps { get; set; }
        /// <summary>
        /// 测试平台（前端传入 0-4）：0=Web/未指定（更新时语义为"不修改平台"），1/2=Android App，3/4=iOS。
        /// 持久化载体：TestStepComplete JSON 顶层 "platform" 键（"app"/"ios"），零 DB 加列；
        /// 执行时 OrchestratorEngine.ResolveTestPlatform 据此路由（P-Platform-Persist）。
        /// </summary>
        public int Platform { get; set; } = 0;
    }
}
