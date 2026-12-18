using System.Collections.Generic;
using System.Data.Common;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Data.SqlClient;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Model.APIInput.TestCase;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 权限墙双轨处置 (spec: role-permission-handling-and-case-dualization):
    /// data access for the per-case role-handling columns on TestCaseEntity
    /// (RoleHandleStatus / RoleHandledAt / RoleHandleDetail). Mirrors the
    /// UiDriftService layout — raw SQL for the summary facts + narrow UPDATE
    /// statements that bypass the optimistic-lock check and never touch other
    /// case fields.
    /// </summary>
    public class RoleHandleService : RepositoryFactory
    {
        #region 获取数据

        /// <summary>
        /// Minimal per-case role-handling facts of a project's non-deleted
        /// cases (status / detail / handledAt). The counting itself lives in
        /// RoleHandleBLL.BuildRoleHandleSummary so it stays unit-testable
        /// without a live DB.
        /// </summary>
        public async Task<List<RoleHandleCaseFact>> GetRoleHandleFactsAsync(long projectId)
        {
            var parameters = new DbParameter[]
            {
                new SqlParameter("@ProjectId", projectId),
            };
            var rows = await this.BaseRepository().FindList<RoleHandleCaseFact>(
                BuildRoleHandleFactsSql(), parameters);
            return rows.ToList();
        }

        /// <summary>
        /// Facts SQL for GetRoleHandleFactsAsync. Internal static for unit
        /// tests — pins the non-deleted scope and the ISNULL normalization
        /// (legacy NULL statuses/details count as '' like the entity defaults).
        /// </summary>
        internal static string BuildRoleHandleFactsSql()
        {
            return @"SELECT ISNULL(RoleHandleStatus, '') AS Status,
                            ISNULL(RoleHandleDetail, '') AS Detail,
                            RoleHandledAt AS HandledAt
                     FROM [dbo].[TestCaseEntity]
                     WHERE ProjectId = @ProjectId
                       AND ISNULL(BaseIsDelete, 0) = 0";
        }

        #endregion

        #region 提交数据

        /// <summary>
        /// Narrow per-case role-handling write: only RoleHandleStatus /
        /// RoleHandleDetail / RoleHandledAt (+ BaseModifyTime) are touched.
        /// The requested roleId ONLY fills an EMPTY RoleId — a non-empty
        /// (manual) RoleId is never overwritten (spec "RoleId 只填空值不覆盖",
        /// enforced in the CASE expression row by row). Direct SQL bypasses
        /// the optimistic-lock check like ExecuteUiDriftStatusUpdateAsync.
        /// Returns rows affected (0 = unknown TestCaseId).
        /// </summary>
        public async Task<int> ExecuteRoleHandleStatusUpdateAsync(
            long testCaseId, string status, string detail, string roleId)
        {
            return await this.BaseRepository().ExecuteBySql(
                BuildRoleHandleStatusUpdateSql(), BuildRoleHandleStatusUpdateParameters(
                    testCaseId, status, detail, roleId));
        }

        /// <summary>
        /// Update SQL for ExecuteRoleHandleStatusUpdateAsync. Internal static
        /// for unit tests — pins the RoleId-只填空值不覆盖 contract (the CASE
        /// keeps an existing non-empty RoleId) and the narrow column set.
        /// </summary>
        internal static string BuildRoleHandleStatusUpdateSql()
        {
            return @"UPDATE [dbo].[TestCaseEntity]
                     SET RoleHandleStatus = @Status,
                         RoleHandleDetail = @Detail,
                         RoleHandledAt = GETDATE(),
                         RoleId = CASE
                             WHEN @RoleId IS NULL OR @RoleId = '' THEN RoleId
                             WHEN RoleId IS NULL OR RoleId = '' THEN @RoleId
                             ELSE RoleId END,
                         BaseModifyTime = GETDATE()
                     WHERE Id = @Id";
        }

        /// <summary>Parameters for BuildRoleHandleStatusUpdateSql (internal static for tests).</summary>
        internal static DbParameter[] BuildRoleHandleStatusUpdateParameters(
            long testCaseId, string status, string detail, string roleId)
        {
            return new DbParameter[]
            {
                new SqlParameter("@Status", (object)status ?? System.DBNull.Value),
                new SqlParameter("@Detail", (object)detail ?? System.DBNull.Value),
                new SqlParameter("@RoleId", (object)roleId ?? System.DBNull.Value),
                new SqlParameter("@Id", testCaseId),
            };
        }

        /// <summary>
        /// Narrow confirm write (medium-confidence Popconfirm 一键确认):
        /// RoleHandleDetail = 'confirmed' + RoleHandledAt = now. Status is
        /// untouched (the case keeps its role_privileged marker). Returns rows
        /// affected (0 = unknown TestCaseId).
        /// </summary>
        public async Task<int> ExecuteRoleHandleConfirmAsync(long caseId)
        {
            return await this.BaseRepository().ExecuteBySql(
                BuildRoleHandleConfirmSql(), new DbParameter[]
                {
                    new SqlParameter("@Id", caseId),
                });
        }

        /// <summary>Confirm SQL for ExecuteRoleHandleConfirmAsync (internal static for tests).</summary>
        internal static string BuildRoleHandleConfirmSql()
        {
            return @"UPDATE [dbo].[TestCaseEntity]
                     SET RoleHandleDetail = 'confirmed',
                         RoleHandledAt = GETDATE(),
                         BaseModifyTime = GETDATE()
                     WHERE Id = @Id";
        }

        #endregion
    }
}
