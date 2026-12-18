using Newtonsoft.Json;
using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// 测试用例历史记录实体类
    /// </summary>
    [Table("TestCaseRunHistoryEntity")]
    public class TestCaseRunHistoryEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long LibraryId { get; set; }
        /// <summary>
        /// 环境Id
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        /// <summary>
        /// 角色Id
        /// </summary>
        /// <returns></returns>
        [StringLength(200)]
        public string RoleId { get; set; }
        /// <summary>
        /// 使用的AgentAccountId
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long AgentAccountId { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long FileUploadId { get; set; }
        [MaxLength(100)]
        public string TestId { get; set; }
        [MaxLength(500)]
        public string TestName { get; set; }
        public string TestCaseDetail { get; set; }
        [MaxLength(200)]
        public string Module { get; set; }
        public int Priority { get; set; }
        public string Status { get; set; }
        public string ExpectedResult { get; set; }
        public string ActualResult { get; set; }
        public TestCaseRunResult RunResult { get; set; }
        public TestCaseRunStatus RunStatus { get; set; } = TestCaseRunStatus.NoRun;
        [MaxLength(50)]
        public string RunGuid { get; set; }
        /// <summary>
        /// 逻辑运行标识：按 (TestCaseId+EnvironmentId+SuiteId) 三元组在首次创建 RunHistory 时生成，
        /// 之后每次 run 保持不变。用于前端查询、locked step GenPhase 保留等"用例身份"场景。
        /// RunGuid 仍每次 run 变化，用于 trace/debug/capabilitygap 的"执行流程"隔离。
        /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
        /// </summary>
        [MaxLength(50)]
        public string LogicalRunGuid { get; set; }
        public bool IsRunFromStart { get; set; } = false;
        [MaxLength(50)]
        public string RunBatchGuid { get; set; }
        public string PostResult { get; set; }
        // FailureCategoryEnum value: ENV / TEST_DATA / HARNESS / EXEC / NONE
        public string FailureCategory { get; set; }
        /// <summary>
        /// 是否锁定了代码 1-锁定 0 未锁定
        /// </summary>
        public bool IsLockQuery { get; set; } = false;
        [MaxLength(50)]
        public string MD5 { get; set; }
        /// <summary>
        /// 是否是监视模式
        /// </summary>
        public bool IsMonitor { get; set; } = false;
        /// <summary>
        /// 开始运行时间
        /// </summary>
        public DateTime? StartRunTime { get; set; }
        /// <summary>
        /// 结束运行时间
        /// </summary>
        public DateTime? EndRunTime { get; set; }
        /// <summary>
        /// Per-step heartbeat: updated by OrchestratorStepExecutor before each step.
        /// Used by CleanGhostRunningAsync to detect truly stuck cases (no step progress).
        /// Spec: single-owner-session-lifecycle/spec.md Change 3
        /// </summary>
        public DateTime? LastStepTime { get; set; }
        /// <summary>
        /// 标签
        /// </summary>
        [MaxLength(200)]
        public string? Tag { get; set; }

        [Obsolete("Read-only audit snapshot. TSC now lives on TestCaseEntity (Phase A migration). Do not write after creation.")]
        public string TestStepComplete { get; set; }
        ///// <summary>
        /// 测试阶段
        /// </summary>
        public string TestPhase { get; set; }
        /// <summary>
        /// 前置条件
        /// </summary>
        public string Preconditions { get; set; }
        /// <summary>
        /// TestCaseEntity表的ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }

        /// <summary>
        /// 0- 日常调试或运行单个多个测试用例 
        /// 4- 批量运行测试用例
        /// </summary>
        public ScreenNameEnum ScreenName { get; set; }

        public string IssueSummary { get; set; }
        public string ProblemCategory { get; set; }
        public string AiSuggestion { get; set; }
        /// <summary>
        /// testStep参数相关
        /// </summary>
        public string TestStepCompleteParameter { get; set; }
        /// <summary>
        /// 套件ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }

        /// <summary>
        /// Reason a Deferred case is waiting. Distinguishes two Deferred semantics:
        /// - "Dependency" (or null): waiting for upstream variable (TestCaseDependencyEdge)
        /// - "LoginMutex": waiting for same-LoginKey (RoleId) predecessor to complete
        ///   (TestCaseLoginMutexChain). Released regardless of predecessor success/failure.
        /// </summary>
        [MaxLength(50)]
        public string DeferredReason { get; set; }
    }
}