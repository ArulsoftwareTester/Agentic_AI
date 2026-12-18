using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.SiteAware;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.APIInput.TestCase
{
    public class TestCaseModel
    {
        /// <summary>
        /// 用于代码内查询的longID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long LongId { get; set; }
        public string Id { get; set; }
        public string ProjectId { get; set; }
        public string AccountId { get; set; }
        public string LibraryId { get; set; }
        public string FileUploadId { get; set; }
        public string TestId { get; set; }
        public string TestName { get; set; }
        public string TestCaseDetail { get; set; }
        public string Module { get; set; }
        public int Priority { get; set; }
        public string Status { get; set; }
        public string ExpectedResult { get; set; }
        public string ActualResult { get; set; }
        public TestCaseRunResult RunResult { get; set; }
        public TestCaseRunStatus RunStatus { get; set; } = TestCaseRunStatus.NoRun;
        public string PostResult { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long RunHistoryId { get; set; }
        public string RunGuid { get; set; }
        public bool IsLockQuery { get; set; } = false;
        public string MD5 { get; set; }
        public bool IsMonitor { get; set; } = false;
        public DateTime? StartRunTime { get; set; }
        public DateTime? EndRunTime { get; set; }
        public string AssociateTestSuite { get; set; }
        public string SuiteName { get; set; }
        public string Tag { get; set; }
        public string TestPhase { get; set; }
        public string TestStepComplete { get; set; }
        public string BrckingChangeId { get; set; }
        // 0：更新，1：增加，2：删除，4：无变动
        public CompareStatusEnum? MapType { get; set; }
        public string Preconditions { get; set; }
        //AI建议
        public string Effect { get; set; }
        public string Role { get; set; }
        public string EnvironmentId { get; set; }
        public string EnvironmentName { get; set; }
        public string CasetempId { get; set; }
        public string OptimizeBatchLogId { get; set; }
        public string CaseArchiveId { get; set; }
        public DateTime BaseModifyTime { get; set; }
        public int IsAutomation { get; set; }
        public int NewCreate { get; set; }
        public bool AutoStepLock { get; set; } = true;
        public ScreenNameEnum? ScreenName { get; set; }

        /// <summary>
        /// P5-UiDrift (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec):
        /// per-case UI-drift verdict stamped at precheck time —
        /// "clean" (steps use live labels) / "drifted" (steps reference
        /// renamed/removed labels; the failure is FE-source staleness, not a
        /// case defect) / "not_checked". Surfaced in the suite table as a
        /// badge column so drift-dependent cases are visible at a glance.
        /// </summary>
        public string UiDriftStatus { get; set; } = "not_checked";

        /// <summary>P5-UiDrift: human-readable diff, e.g. "step 2: '+ New Reference' → '＋ New Case' (renamed in live UI)".</summary>
        public string UiDriftDetail { get; set; }

        /// <summary>
        /// Versioned-baseline drift triage (spec: versioned-baseline-drift-triage):
        /// FE baseline version the changed/unchanged verdict targets (e.g.
        /// "v1.2"). Empty = no versioned verdict yet. Shown in the Library row
        /// tooltip next to UiDriftDetail.
        /// Since the version-master revision this is the STABLE VersionCode
        /// proxy key (DriftVersionMasterEntity.VersionCode).
        /// </summary>
        public string DriftBaselineVersion { get; set; }

        /// <summary>
        /// Version master (master-data revision): formal display name of the
        /// verdict version resolved from DriftVersionMasterEntity — so a
        /// one-row rename in the master table flows through the case list.
        /// Empty when the case has no versioned verdict or no master row.
        /// </summary>
        public string VersionName { get; set; }

        /// <summary>
        /// 权限墙双轨处置 (spec: role-permission-handling-and-case-dualization):
        /// per-case role-handling marker — "" (legacy/untouched) /
        /// "role_wall" (权限墙负向用例) / "role_privileged" (有权限克隆) /
        /// "needs_human" (待人工). Drives the Library "Role Handling (N)"
        /// stat block chips (yellow=wall, blue=privileged).
        /// </summary>
        public string RoleHandleStatus { get; set; }

        /// <summary>权限墙双轨处置: server time of the latest handling; NULL = 未处置.</summary>
        public DateTime? RoleHandledAt { get; set; }

        /// <summary>
        /// 权限墙双轨处置: 处置明细/证据（取证角色 + 源码证据 文件:行 + 置信度;
        /// "confirmed" after medium-confidence Popconfirm; contains
        /// "wall_broken" for the 权限墙失效 alarm). Shown in the Library row
        /// tooltip next to UiDriftDetail.
        /// </summary>
        public string RoleHandleDetail { get; set; }

        /// <summary>
        /// 用例详情解析后的路由平台 int（spec: app-ux-journey-design §4.4/P1-1）。
        /// 业务含义：前端不解码 Base64 TSC，由服务端解析后回显用例平台。
        /// 取值范围：0=Web/Playwright, 1=Android/Appium, 2=iOS/Appium；默认 0（Web）。
        /// 解析口径：TSC 顶层 platform 键（ios=2/app=1/web=0）→ StartUrl "app://" 前缀兜底（→1）→ 0，
        /// 见 TestPlatformHelper.ResolveFromEntity（全 try/catch，永不抛出）。
        /// </summary>
        public int PlatformInt { get; set; }

        /// <summary>
        /// P1-Precheck advisory flag (spec: repair-cases-only-pipeline-drop-gates).
        /// "passed" / "failed" / "skipped" / "not_run" — advisory only, never
        /// blocks import or runs. Rendered as a read-only row in the case-detail
        /// verification-results card.
        /// </summary>
        public string PrecheckResult { get; set; } = "not_run";

        /// <summary>P1-Precheck: 1-indexed step where precheck failed (NULL when not failed).</summary>
        public int? PrecheckFailedStep { get; set; }

        /// <summary>P1-Precheck: human-readable failure reason (NULL when not failed).</summary>
        public string PrecheckFailedReason { get; set; }

        /// <summary>
        /// Repair-queue evidence for this case (spec subtask 5.3 human consumer).
        /// Normalized entries read from notes/{project}/harness/repair_queue.json
        /// matched by case identity (see RepairQueueEvidenceService). Each entry:
        /// { stage, step_no, root_cause, evidence{static|probe}, suggested_fix,
        /// fixable, last_verified }. Empty when the case is not flagged. Read-only
        /// display input — never written back.
        /// </summary>
        public Newtonsoft.Json.Linq.JArray PrecheckRepairEntries { get; set; }
    }
}
