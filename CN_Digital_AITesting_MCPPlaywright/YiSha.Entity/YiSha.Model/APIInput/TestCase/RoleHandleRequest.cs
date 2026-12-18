using System;
using System.Collections.Generic;
using Newtonsoft.Json;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// 权限墙双轨处置 (spec: role-permission-handling-and-case-dualization):
    /// request body for POST /TestCase/UpdateRoleHandleStatus. Bulk-writes the
    /// per-case role-handling marker (RoleHandleStatus + RoleHandleDetail +
    /// RoleHandledAt) and backfills RoleId.
    ///
    /// RoleId safety contract (spec "角色回填安全"):
    ///   - RoleId 只填空值 — a case's existing (manual) RoleId is NEVER
    ///     overwritten; only empty/null RoleIds are filled.
    ///   - 角色名 ∈ AgentAccountSecret 角色域 — the requested RoleId must exist
    ///     among the project's account-table roles (AgentAccountSecret rows of
    ///     the project's environments, AgentAccountSecretService.ProjectId
    ///     expansion); an illegal role is REJECTED before any write.
    /// </summary>
    public class UpdateRoleHandleStatusRequest
    {
        /// <summary>Project scope for the role-domain validation (required).</summary>
        public long ProjectId { get; set; }

        /// <summary>TestCaseEntity ids to stamp (required, non-empty).</summary>
        public List<long> CaseIds { get; set; } = new();

        /// <summary>
        /// Closed set: "role_wall" | "role_privileged" | "needs_human".
        /// </summary>
        public string Status { get; set; }

        /// <summary>
        /// 处置明细/证据（取证角色、源码证据 文件:行、置信度）；写入
        /// RoleHandleDetail。NULL/empty 清空明细（wall_broken 告警也存这里）。
        /// </summary>
        public string Detail { get; set; }

        /// <summary>
        /// 回填的处置角色（导致 403 的角色 / 取证出的最小有权限角色）。空 =
        /// 不做 RoleId 回填。非空时校验角色域 + 只填空值不覆盖。
        /// </summary>
        public string RoleId { get; set; }
    }

    /// <summary>Response body for POST /TestCase/UpdateRoleHandleStatus.</summary>
    public class UpdateRoleHandleStatusResponse
    {
        /// <summary>TestCaseEntity rows actually updated (rows affected).</summary>
        public int Updated { get; set; }

        /// <summary>Cases whose EMPTY RoleId was filled with the requested role.</summary>
        public int RoleIdBackfilled { get; set; }

        /// <summary>
        /// Cases whose RoleId was kept untouched (manual value protected —
        /// 非空不覆盖). Only counted when RoleId was requested.
        /// </summary>
        public int RoleIdSkipped { get; set; }
    }

    /// <summary>
    /// Request body for POST /TestCase/ConfirmRoleHandle (medium-confidence
    /// Popconfirm 一键确认): sets RoleHandleDetail='confirmed' and — when
    /// environmentId is supplied — enqueues the case via the existing
    /// TestCaseEnqueueService batch mechanism (same path as EnqueueAllForProject).
    /// </summary>
    public class ConfirmRoleHandleRequest
    {
        /// <summary>The privileged clone case to confirm (required).</summary>
        public long CaseId { get; set; }

        /// <summary>
        /// Environment for the enqueue (required to actually enqueue; when
        /// absent the confirm write still happens but the case is NOT queued).
        /// </summary>
        public long EnvironmentId { get; set; }

        /// <summary>Optional suite to attribute the enqueue to.</summary>
        public long SuiteId { get; set; }
    }

    /// <summary>Response body for POST /TestCase/ConfirmRoleHandle.</summary>
    public class ConfirmRoleHandleResponse
    {
        /// <summary>1 when the confirm write landed (0 rows → case unknown).</summary>
        public int Updated { get; set; }

        /// <summary>Whether the case was enqueued (requires environmentId).</summary>
        public bool Enqueued { get; set; }

        /// <summary>BatchRunId when enqueued.</summary>
        public string BatchRunId { get; set; }
    }

    /// <summary>
    /// Response body for GET /TestCase/GetRoleHandleSummary — the Library
    /// "Role Handling (N)" stat block + Home Role Handling tab counters.
    /// wall_broken counts non-deleted cases whose RoleHandleDetail contains
    /// 'wall_broken' (权限墙失效 alarm, 安全级发现).
    /// JsonProperty pins the FE contract (snake_case keys like
    /// DriftVersionSummaryResponse) — the API's global resolver keeps
    /// PascalCase, which the FE cannot read.
    /// </summary>
    public class RoleHandleSummaryResponse
    {
        /// <summary>Cases marked role_wall (权限墙负向用例).</summary>
        [JsonProperty("wall")]
        public int Wall { get; set; }

        /// <summary>Cases marked role_privileged (有权限克隆).</summary>
        [JsonProperty("privileged")]
        public int Privileged { get; set; }

        /// <summary>Cases marked needs_human (待人工).</summary>
        [JsonProperty("needs_human")]
        public int NeedsHuman { get; set; }

        /// <summary>Cases whose RoleHandleDetail contains 'wall_broken'.</summary>
        [JsonProperty("wall_broken")]
        public int WallBroken { get; set; }

        /// <summary>
        /// Medium-confidence privileged clones awaiting confirmation (待确认):
        /// RoleHandleStatus = 'role_privileged' AND (RoleHandleDetail IS NULL
        /// OR '' OR LIKE '%pending%') — the same rule as the MainTable pending
        /// judgment and the Library list filter roleHandleStatus=pending.
        /// </summary>
        [JsonProperty("pending")]
        public int Pending { get; set; }

        /// <summary>MAX(RoleHandledAt) over non-deleted cases; NULL = never handled.</summary>
        [JsonProperty("lastHandledAt")]
        public DateTime? LastHandledAt { get; set; }
    }

    /// <summary>
    /// Per-case minimal fact tuple fetched by RoleHandleService for the
    /// summary counting (kept public so the counting stays unit-testable
    /// without a live DB — RoleHandleBLL.BuildRoleHandleSummary).
    /// </summary>
    public class RoleHandleCaseFact
    {
        /// <summary>TestCaseEntity.RoleHandleStatus ('' legacy untouched).</summary>
        public string Status { get; set; }

        /// <summary>TestCaseEntity.RoleHandleDetail.</summary>
        public string Detail { get; set; }

        /// <summary>TestCaseEntity.RoleHandledAt.</summary>
        public DateTime? HandledAt { get; set; }
    }
}
