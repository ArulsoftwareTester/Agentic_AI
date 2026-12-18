using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 权限墙双轨处置 (spec: role-permission-handling-and-case-dualization):
    /// business layer for the role-handling loop.
    ///
    /// Flow (driven by the Python role_recovery orchestrator and the Library/
    /// Home UI):
    ///   1. role_recovery detects permission-denied failures and calls
    ///      POST /TestCase/UpdateRoleHandleStatus to mark the original case
    ///      role_wall (backfilling the 403-causing role) and the privileged
    ///      clone role_privileged (backfilling the forensics' minimal role).
    ///   2. The Library "Role Handling (N)" block and the Home Role Handling
    ///      tab read GET /TestCase/GetRoleHandleSummary.
    ///   3. medium-confidence privileged cases stay needs-confirmation until
    ///      POST /TestCase/ConfirmRoleHandle sets detail='confirmed' and the
    ///      controller enqueues them via the existing TestCaseEnqueueService
    ///      batch mechanism (same path as EnqueueAllForProject).
    ///
    /// Testability: DB access goes through the RoleHandleService and virtual
    /// hooks (ExecuteRoleHandleStatusUpdateAsync / ExecuteRoleHandleConfirmAsync)
    /// so tests can subclass without a real DB; the summary counting and the
    /// role-domain validation are internal static pure functions.
    /// </summary>
    public class RoleHandleBLL
    {
        private readonly RoleHandleService _roleHandleService;
        private readonly AgentAccountSecretService _agentAccountSecretService;
        private readonly TestCaseBLL _testCaseBLL;

        public RoleHandleBLL() : this(null, null, null) { }

        public RoleHandleBLL(
            RoleHandleService roleHandleService = null,
            AgentAccountSecretService agentAccountSecretService = null,
            TestCaseBLL testCaseBLL = null)
        {
            _roleHandleService = roleHandleService ?? new RoleHandleService();
            _agentAccountSecretService = agentAccountSecretService ?? new AgentAccountSecretService();
            _testCaseBLL = testCaseBLL ?? new TestCaseBLL();
        }

        #region 获取数据

        /// <summary>
        /// Project-level role-handling summary: wall / privileged / needs_human
        /// counts + wall_broken (RoleHandleDetail contains 'wall_broken' —
        /// 权限墙失效 alarm, 安全级发现) + lastHandledAt (MAX RoleHandledAt).
        /// Non-deleted cases only. Backs GET /TestCase/GetRoleHandleSummary.
        /// </summary>
        public virtual async Task<RoleHandleSummaryResponse> GetRoleHandleSummaryAsync(long projectId)
        {
            if (projectId <= 0)
            {
                throw new ArgumentException("projectId is required");
            }
            var facts = await _roleHandleService.GetRoleHandleFactsAsync(projectId);
            return BuildRoleHandleSummary(facts);
        }

        /// <summary>
        /// Counting rule for the summary (internal static for unit tests):
        ///   Wall        = RoleHandleStatus == 'role_wall'
        ///   Privileged  = RoleHandleStatus == 'role_privileged'
        ///   NeedsHuman  = RoleHandleStatus == 'needs_human'
        ///   Pending     = medium-confidence privileged clones awaiting
        ///                 confirmation (待确认): RoleHandleStatus =
        ///                 'role_privileged' AND (RoleHandleDetail IS NULL OR
        ///                 '' OR LIKE '%pending%') — same rule as the MainTable
        ///                 pending judgment and the Library list filter
        ///                 roleHandleStatus=pending. Subset of Privileged
        ///                 (NOT additive to it).
        ///   WallBroken  = RoleHandleDetail contains 'wall_broken' (any status,
        ///                 case-insensitive — the alarm may ride along with a
        ///                 wall case's evidence text)
        ///   LastHandledAt = max HandledAt (NULL when never handled)
        /// Legacy rows (NULL/'' status) fall into no bucket.
        /// </summary>
        internal static RoleHandleSummaryResponse BuildRoleHandleSummary(List<RoleHandleCaseFact> facts)
        {
            var response = new RoleHandleSummaryResponse();
            foreach (var fact in facts ?? new List<RoleHandleCaseFact>())
            {
                switch ((fact?.Status ?? "").Trim())
                {
                    case "role_wall":
                        response.Wall++;
                        break;
                    case "role_privileged":
                        response.Privileged++;
                        if (IsPendingPrivilegedDetail(fact?.Detail))
                        {
                            response.Pending++;
                        }
                        break;
                    case "needs_human":
                        response.NeedsHuman++;
                        break;
                }
                if ((fact?.Detail ?? "").IndexOf(WallBrokenMarker, StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    response.WallBroken++;
                }
                if (fact?.HandledAt.HasValue == true
                    && (!response.LastHandledAt.HasValue || fact.HandledAt.Value > response.LastHandledAt.Value))
                {
                    response.LastHandledAt = fact.HandledAt;
                }
            }
            return response;
        }

        /// <summary>Marker text inside RoleHandleDetail that flags 权限墙失效 (wall_broken).</summary>
        internal const string WallBrokenMarker = "wall_broken";

        /// <summary>
        /// Pending (待确认) detail rule for a role_privileged row — mirrors the
        /// SQL filter (RoleHandleDetail IS NULL OR '' OR LIKE '%pending%') and
        /// the FE MainTable judgment (!detail || detail.includes('pending')).
        /// Internal static for unit tests.
        /// </summary>
        internal static bool IsPendingPrivilegedDetail(string detail)
        {
            return string.IsNullOrEmpty(detail)
                || detail.IndexOf("pending", StringComparison.OrdinalIgnoreCase) >= 0;
        }

        #endregion

        #region 提交数据

        /// <summary>
        /// Bulk-write the role-handling marker. Validation BEFORE any write:
        ///   - status ∈ closed set (role_wall / role_privileged / needs_human),
        ///   - every caseId must exist under the request's projectId,
        ///   - the requested RoleId (when given) ∈ the project's
        ///     AgentAccountSecret role domain — 非法角色名拒绝写入 (nothing is
        ///     written on any violation; the caller gets an exception whose
        ///     message names the offending role and the allowed domain).
        /// RoleId backfill fills EMPTY RoleIds only — an existing (manual) value
        /// is kept and counted as RoleIdSkipped (非空不覆盖).
        /// Backs POST /TestCase/UpdateRoleHandleStatus.
        /// </summary>
        public virtual async Task<UpdateRoleHandleStatusResponse> UpdateRoleHandleStatusAsync(
            UpdateRoleHandleStatusRequest request)
        {
            if (request == null || request.CaseIds == null || request.CaseIds.Count == 0)
            {
                throw new ArgumentException("caseIds must be a non-empty array");
            }
            if (request.ProjectId <= 0)
            {
                throw new ArgumentException("projectId is required");
            }
            var status = NormalizeRoleHandleStatus(request.Status);

            var cases = await LoadProjectCasesAsync(request.CaseIds, request.ProjectId);

            var requestedRole = (request.RoleId ?? "").Trim();
            int roleIdBackfilled = 0;
            int roleIdSkipped = 0;
            if (requestedRole.Length > 0)
            {
                var allowed = await GetAllowedRoleIdsAsync(request.ProjectId);
                if (!IsAllowedRole(requestedRole, allowed))
                {
                    throw new InvalidOperationException(
                        $"RoleId '{requestedRole}' is not in the AgentAccountSecret role domain of "
                        + $"projectId={request.ProjectId} (allowed: {string.Join(", ", allowed)}) — "
                        + "write rejected (角色域校验失败，非法角色名拒绝写入)");
                }
                foreach (var c in cases)
                {
                    if (string.IsNullOrEmpty(c.RoleId))
                    {
                        roleIdBackfilled++;
                    }
                    else
                    {
                        roleIdSkipped++;
                        LogHelper.Warn(
                            $"[RoleHandle] RoleId kept (manual value protected, 非空不覆盖) — "
                            + $"caseId={c.Id}, existing='{c.RoleId}'");
                    }
                }
            }

            int updated = 0;
            foreach (var c in cases)
            {
                updated += await ExecuteRoleHandleStatusUpdateAsync(
                    c.Id.Value, status, request.Detail,
                    requestedRole.Length > 0 ? requestedRole : null);
            }
            LogHelper.Info(
                $"[RoleHandle] UpdateRoleHandleStatus — projectId={request.ProjectId}, "
                + $"cases={cases.Count}, status={status}, updated={updated}, "
                + $"roleIdBackfilled={roleIdBackfilled}, roleIdSkipped={roleIdSkipped}");
            return new UpdateRoleHandleStatusResponse
            {
                Updated = updated,
                RoleIdBackfilled = roleIdBackfilled,
                RoleIdSkipped = roleIdSkipped,
            };
        }

        /// <summary>
        /// Confirm one medium-confidence privileged case (Popconfirm 一键确认):
        /// RoleHandleDetail = 'confirmed' + RoleHandledAt = now. Enqueueing is
        /// the controller's job (it owns the TestCaseEnqueueService). Returns
        /// rows affected (0 = unknown caseId).
        /// Backs POST /TestCase/ConfirmRoleHandle.
        /// </summary>
        public virtual async Task<int> ConfirmRoleHandleAsync(long caseId)
        {
            if (caseId <= 0)
            {
                throw new ArgumentException("caseId must be positive");
            }
            int updated = await ExecuteRoleHandleConfirmAsync(caseId);
            LogHelper.Info($"[RoleHandle] ConfirmRoleHandle — caseId={caseId}, updated={updated}");
            return updated;
        }

        #endregion

        #region 私有方法

        /// <summary>Closed-set normalization for the role-handling status (internal static for unit tests).</summary>
        internal static string NormalizeRoleHandleStatus(string status)
        {
            var trimmed = (status ?? "").Trim();
            switch (trimmed)
            {
                case "role_wall":
                case "role_privileged":
                case "needs_human":
                    return trimmed;
                default:
                    throw new InvalidOperationException(
                        $"roleHandleStatus must be one of: role_wall, role_privileged, needs_human (got '{status ?? ""}')");
            }
        }

        /// <summary>
        /// Role-domain check: case-insensitive exact membership in the
        /// environment account table's role set (the same match rule
        /// AgentAccountSecretService priority 2 uses for RoleId → account).
        /// An EMPTY requested role trivially passes (nothing to backfill).
        /// Internal static for unit tests.
        /// </summary>
        internal static bool IsAllowedRole(string roleId, IEnumerable<string> allowedRoles)
        {
            var wanted = (roleId ?? "").Trim();
            if (wanted.Length == 0)
            {
                return true;
            }
            return (allowedRoles ?? Enumerable.Empty<string>())
                .Any(r => string.Equals((r ?? "").Trim(), wanted, StringComparison.OrdinalIgnoreCase));
        }

        /// <summary>
        /// Distinct non-empty RoleIds of the environment account rows — the
        /// project's role domain (internal static for unit tests).
        /// </summary>
        internal static List<string> ResolveRoleDomain(IEnumerable<AgentAccountSecretEntity> accounts)
        {
            return (accounts ?? Enumerable.Empty<AgentAccountSecretEntity>())
                .Select(a => (a?.RoleId ?? "").Trim())
                .Where(r => r.Length > 0)
                .Distinct(StringComparer.OrdinalIgnoreCase)
                .OrderBy(r => r, StringComparer.OrdinalIgnoreCase)
                .ToList();
        }

        /// <summary>
        /// Role domain of a project = RoleId set of AgentAccountSecret rows in
        /// the project's environments (AgentAccountSecretService expands
        /// ProjectId → environments, the same 角色-账号匹配 pattern). Virtual
        /// for tests.
        /// </summary>
        protected virtual async Task<List<string>> GetAllowedRoleIdsAsync(long projectId)
        {
            var accounts = await _agentAccountSecretService.GetList(
                new AgentAccountSecretListParam { ProjectId = projectId });
            return ResolveRoleDomain(accounts);
        }

        /// <summary>
        /// Load the request's cases, requiring EVERY caseId to exist under the
        /// given project (cross-project stamping is rejected). Virtual for tests.
        /// </summary>
        protected virtual async Task<List<TestCaseEntity>> LoadProjectCasesAsync(
            List<long> caseIds, long projectId)
        {
            var result = await _testCaseBLL.GetList(new TestCaseListParam
            {
                ProjectId = projectId.ToString(),
                TestCaseIds = caseIds.Select(id => id.ToString()).ToList(),
            });
            var cases = result?.Data ?? new List<TestCaseEntity>();
            return EnsureAllCasesFound(caseIds, cases, projectId);
        }

        /// <summary>
        /// Missing-case guard (internal static pure function, shared by
        /// LoadProjectCasesAsync and the test stub): every caseId must be
        /// present in <paramref name="cases"/> — anything absent did not exist
        /// under the request's projectId and rejects the whole write. Returns
        /// the loaded cases untouched when all ids are found.
        /// </summary>
        internal static List<TestCaseEntity> EnsureAllCasesFound(
            List<long> caseIds, List<TestCaseEntity> cases, long projectId)
        {
            var loaded = cases ?? new List<TestCaseEntity>();
            var wanted = (caseIds ?? new List<long>()).Distinct().ToList();
            var found = loaded
                .Where(c => c.Id.HasValue && wanted.Contains(c.Id.Value))
                .Select(c => c.Id.Value)
                .Distinct()
                .ToList();
            var missing = wanted.Except(found).ToList();
            if (missing.Any())
            {
                throw new InvalidOperationException(
                    $"case(s) not found in projectId={projectId}: {string.Join(", ", missing)}");
            }
            return loaded;
        }

        /// <summary>Narrow per-case update hook (virtual for tests — mirrors UiDriftBLL).</summary>
        protected virtual Task<int> ExecuteRoleHandleStatusUpdateAsync(
            long testCaseId, string status, string detail, string roleId)
        {
            return _roleHandleService.ExecuteRoleHandleStatusUpdateAsync(
                testCaseId, status, detail, roleId);
        }

        /// <summary>Narrow confirm hook (virtual for tests).</summary>
        protected virtual Task<int> ExecuteRoleHandleConfirmAsync(long caseId)
        {
            return _roleHandleService.ExecuteRoleHandleConfirmAsync(caseId);
        }
        #endregion
    }
}
