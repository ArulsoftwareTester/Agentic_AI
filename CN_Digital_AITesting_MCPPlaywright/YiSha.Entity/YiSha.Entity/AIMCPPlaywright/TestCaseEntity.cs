using Newtonsoft.Json;
using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestCaseEntity")]
    public class TestCaseEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        /// <summary>
        /// [Obsolete] 该属性已弃用，请勿使用。
        /// </summary>
        [Obsolete("该属性已弃用，请勿使用。")]
        [JsonConverter(typeof(StringJsonConverter))]
        public long AccountId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long LibraryId { get; set; }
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
        [Obsolete("该属性已弃用，请勿使用。")]
        public TestCaseRunResult RunResult { get; set; }
        [Obsolete("该属性已弃用，请勿使用。")]
        public TestCaseRunStatus RunStatus { get; set; } = TestCaseRunStatus.NoRun;
        [Obsolete("该属性已弃用，请勿使用。")]
        [MaxLength(50)]
        public string RunGuid { get; set; }
        [Obsolete("该属性已弃用，请勿使用。")]
        public string PostResult { get; set; }
        public bool IsLockQuery { get; set; } = false;
        public bool AutoStepLock { get; set; } = true;
        [MaxLength(50)]
        public string MD5 { get; set; }
        [Obsolete("该属性已弃用，请勿使用。")]
        /// <summary>
        /// 是否是监视模式
        /// </summary>
        public bool IsMonitor { get; set; } = false;
        [Obsolete("该属性已弃用，请勿使用。")]
        /// <summary>
        /// 开始运行时间
        /// </summary>
        public DateTime? StartRunTime { get; set; }
        [Obsolete("该属性已弃用，请勿使用。")]
        /// <summary>
        /// 结束运行时间
        /// </summary>
        public DateTime? EndRunTime { get; set; }
        /// <summary>
        /// 标签
        /// </summary>
        [MaxLength(200)]
        public string? Tag { get; set; }
        /// <summary>
        /// P-Fix-StartUrl (harness-runtime-executability-precheck): URL the browser MUST be on
        /// before step 1 executes. The orchestrator calls page.goto(StartUrl) before step 1
        /// when this field is non-null. NULL = legacy behavior (no reset, preserves backward compat).
        ///
        /// Derivation priority (set by case generators):
        ///   (1) First step is navigate → StartUrl = navigate target's URL (via ROUTE_TO_MENU)
        ///   (2) First step is select/click on global element (project navigator, header menu)
        ///       → StartUrl = "/home" (canonical landing after global interaction)
        ///   (3) Otherwise → StartUrl = "/home" (safest default)
        /// </summary>
        [MaxLength(500)]
        public string? StartUrl { get; set; }
        /// <summary>
        /// P1-Precheck (harness-runtime-executability-precheck): result of the runtime
        /// executability precheck stage. The precheck executes the first N=4 steps of
        /// each case against a clean headless browser session and verifies each step's
        /// target is reachable from the prior step's page state.
        ///
        /// Values:
        ///   - "not_run" (default / legacy): case has not been prechecked yet.
        ///     Legacy cases preserve this value so existing batch runs are not broken.
        ///   - "passed": all first-N steps executed cleanly and each step's target was
        ///     reachable from the prior step's page state.
        ///   - "failed": at least one step's target was unreachable, OR a step execution
        ///     error occurred (timeout / exception). See PrecheckFailedStep +
        ///     PrecheckFailedReason for details.
        ///   - "skipped": precheck could not complete for this case due to an
        ///     environment issue (browser crash, network error). Distinct from "failed"
        ///     because the case itself may be fine — the environment was broken.
        ///
        /// case_importer stamps this field from precheck_results.json (written by
        /// the _80_precheck pipeline stage). Cases with "failed" are imported with
        /// RunStatus=Blocked so they don't pollute batch-run pass-rate metrics.
        /// </summary>
        [MaxLength(20)]
        public string PrecheckResult { get; set; } = "not_run";
        /// <summary>
        /// P1-Precheck: step number where precheck failed (1-indexed). NULL when
        /// precheck passed or was not run. Used by the UI to surface "Step N failed"
        /// in the batch-run result page's "Still failed" expandable list.
        /// </summary>
        public int? PrecheckFailedStep { get; set; }
        /// <summary>
        /// P1-Precheck: reason for precheck failure. Two canonical patterns:
        ///   - "target_unreachable_from_prior_step_state": the step's target element
        ///     was not present on the page after the prior step executed (e.g. Fill
        ///     Extension Secret without first opening the Edit modal).
        ///   - "step_execution_error: &lt;error&gt;": the step's sample_code raised an
        ///     exception or timed out (e.g. Playwright TimeoutError, Python exception).
        /// </summary>
        [MaxLength(500)]
        public string? PrecheckFailedReason { get; set; }
        /// <summary>
        /// P5-UiDrift (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): UI-drift
        /// verdict for this case, derived at precheck time by comparing each step's
        /// IntentHint label against the live label the executor actually matched.
        ///
        /// Values:
        ///   - "not_checked" (default / legacy): case has not been prechecked since
        ///     the drift-annotation feature landed.
        ///   - "clean": every step's IntentHint label matched the live UI directly
        ///     (source truth == live truth for this case's elements).
        ///   - "drifted": at least one step's label only matched via a
        ///     live_ui_overrides remap, or the live label differs from the hint —
        ///     the case depends on override truth rather than source truth. See
        ///     UiDriftDetail for the concrete diff (e.g. "'+ New Reference' →
        ///     '＋ New Case' (live_ui_overrides remap)").
        ///
        /// Answers W5 at a glance: after a FE deploy without git access, which
        /// cases are running against stale source and depend on overrides.
        /// </summary>
        [MaxLength(20)]
        public string UiDriftStatus { get; set; } = "not_checked";
        /// <summary>
        /// P5-UiDrift: human-readable drift evidence. Example:
        /// "'+ New Reference' → '＋ New Case' (live_ui_overrides remap)".
        /// NULL/empty when UiDriftStatus is clean or not_checked.
        /// </summary>
        [MaxLength(500)]
        public string? UiDriftDetail { get; set; }
        /// <summary>
        /// Versioned-baseline drift triage (spec: versioned-baseline-drift-triage):
        /// FE baseline version this case's changed/unchanged verdict was computed
        /// against (e.g. "v1.2"). Empty = no versioned verdict yet (legacy rows).
        /// </summary>
        [MaxLength(32)]
        public string DriftBaselineVersion { get; set; } = "";
        /// <summary>
        /// 权限墙双轨处置 (spec: role-permission-handling-and-case-dualization):
        /// per-case role-handling marker written by UpdateRoleHandleStatus.
        /// Values:
        ///   - "" (default / legacy): case untouched by role handling.
        ///   - "role_wall": 原 case = 权限墙负向用例（保留语义，回填导致 403 的角色）。
        ///   - "role_privileged": 有权限克隆 case（RoleId=取证出的最小有权限角色）。
        ///   - "needs_human": 取证 low/无证据，只回填 wall 角色，待人工处理。
        /// </summary>
        [MaxLength(20)]
        public string RoleHandleStatus { get; set; } = "";
        /// <summary>
        /// 权限墙双轨处置: 最近一次角色处置时间（服务器时间）；NULL = 未处置。
        /// </summary>
        public DateTime? RoleHandledAt { get; set; }
        /// <summary>
        /// 权限墙双轨处置: 处置明细/证据（取证角色、源码证据 文件:行、置信度；
        /// medium 待人工确认后置 "confirmed"；wall case 重跑出现业务成功信号时
        /// 写入 "wall_broken" 告警 —— GetRoleHandleSummary 的 wall_broken 计数
        /// 即 RoleHandleDetail 含 'wall_broken' 的行数）。NULL/empty = 无明细。
        /// </summary>
        public string RoleHandleDetail { get; set; }
        /// <summary>
        /// 是否需要登录。null=使用项目默认值（默认 true=需要登录）
        /// 注意: 数据库暂无此列，通过 [NotMapped] 避免 SQL 查询报错。
        ///       登录判断逻辑在 OrchestratorEngine 中通过 RoleId + AgentAccountSecret 间接决定。
        /// </summary>
        [NotMapped]
        public bool? RequiresLogin { get; set; }
        /// <summary>
        /// 步步沉淀概念映射：
        /// 本字段负责：用户意图存储（自然语言描述，如"在用户名输入框填入 testuser"）。
        /// TestStepComplete 是标准化后的步骤列表（JSON 字符串），含自然语言 step 描述，
        /// 是所有执行模式的唯一数据源（Run From Start / Run From Standard 均基于此）。
        /// 每条 step 的 action 字段即"用户意图"的自然语言表达。
        /// 注：任务描述提及的 ActionText 字段在当前实体中不存在，用户意图实际存储于此字段。
        /// 例子：'[{"step_no":1,"action":"在用户名输入框填入 testuser","expectation":""}]'
        /// </summary>
        public string TestStepComplete { get; set; }
        /// <summary>
        /// testStep parameter comments
        /// </summary>
        public string TestStepCompleteParameter { get; set; }
        ///// <summary>
        /// 测试阶段
        /// </summary>
        public string TestPhase { get; set; }
        /// <summary>
        /// 前置条件
        /// </summary>
        public string Preconditions { get; set; }
        /// <summary>
        /// 角色
        /// </summary>
        /// <returns></returns>
        [StringLength(200)]
        public string RoleId { get; set; }
        public long OptimizeBatchLogId { get; set; }
        public long CasetempId { get; set; }
        public long CaseArchiveId { get; set; }
        /// <summary>
        /// 备注
        /// </summary>
        public string Requestresolution { get; set; }
        /// <summary>
        /// 是否自动化0手动Manual，1自动Automation
        /// </summary>
        public int IsAutomation { get; set; }
        /// <summary>
        ///是否手动新增0 底色为绿色，1 底色为白色
        /// </summary>
        public int NewCreate { get; set; }
        /// <summary>
        /// 是否已完成 WriteBack
        /// </summary>
        public bool IsWriteBackCompleted { get; set; } = false;

        /// <summary>
        /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 7)
        /// Per-step IntentHint JSON array (one entry per step).
        /// Each entry: {"step_no":1,"action":"click","target":{...},"llm_fallback_eligible":false,"source":"harness_standardize"}
        /// NULL = case not yet standardized by harness (legacy case, falls back to MCP intent_hints.json file).
        /// Updated by harness standardize + resolver stages via POST /api/testcase/{caseId}/intent-hints.
        /// </summary>
        public string IntentHints { get; set; }

        /// <summary>
        /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 7)
        /// Timestamp when IntentHints was last generated/updated by a harness run.
        /// Same value for all steps in one harness run (case-level timestamp).
        /// Used to:
        ///   - Sort cases by "most recently harnessed" in UI
        ///   - Detect stale IntentHints (need re-harness)
        ///   - Group cases by harness run batch
        /// NULL = never harnessed (legacy case).
        /// </summary>
        public DateTime? IntentHintObtainedAt { get; set; }

        /// <summary>
        /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 7)
        /// Case-level LLM fallback eligibility flag (aggregate of per-step flags).
        /// True if ANY step in this case has llm_fallback_eligible=true.
        /// Used for fast filtering in UI ("show me cases that allow LLM fallback").
        /// Per-step granularity is inside IntentHints JSON (each step has its own flag).
        /// Default false = IntentDirect only (90% cases).
        /// </summary>
        public bool LlmFallbackEligible { get; set; } = false;
    }
}
