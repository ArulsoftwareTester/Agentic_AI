using System;
using System.Collections.Generic;
using System.Data.Common;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Data.SqlClient;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// UI-drift auto-detection (spec: ui-drift-auto-detection): data access
    /// for the DOM census snapshot / drift report tables. Mirrors the
    /// AgentAccountSecretService layout (RepositoryFactory + expression
    /// filters for page lists, raw SQL for aggregates).
    /// </summary>
    public class UiDriftService : RepositoryFactory
    {
        #region 获取数据

        /// <summary>
        /// Get the distinct census batches of a project, newest first.
        /// ProbeTime = MAX(ProbeTime) of the batch's rows, ItemCount = row count,
        /// BaselineVersion = MAX(BaselineVersion) (all rows of a batch share the
        /// version; MAX keeps empty legacy batches as '').
        /// </summary>
        public async Task<List<DomCensusBatchModel>> GetBatchesAsync(long projectId, int top)
        {
            string sql = @"SELECT TOP (@Top) BatchId,
                                  MAX(ProbeTime) AS ProbeTime,
                                  COUNT(1) AS ItemCount,
                                  MAX(ISNULL(BaselineVersion, '')) AS BaselineVersion
                           FROM [dbo].[DomCensusSnapshotEntity]
                           WHERE ProjectId = @ProjectId
                           GROUP BY BatchId
                           ORDER BY MAX(ProbeTime) DESC";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@ProjectId", projectId),
                new SqlParameter("@Top", top),
            };
            var rows = await this.BaseRepository().FindList<DomCensusBatchModel>(sql, parameters);
            return rows.ToList();
        }

        /// <summary>
        /// Page through all snapshot rows of one census batch
        /// (pagination follows the TestCaseService.GetPageList convention).
        /// </summary>
        public async Task<List<DomCensusSnapshotEntity>> GetSnapshotPageList(
            DomCensusSnapshotListParam param, Pagination pagination)
        {
            var expression = LinqExtensions.True<DomCensusSnapshotEntity>()
                .And(s => s.ProjectId == param.ProjectId)
                .And(s => s.BatchId == param.BatchId);
            var list = await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        /// <summary>
        /// Latest drift-report rows of a project (the page-level "why" audit
        /// trail: PageName / ElementLabel / ChangeType / Detail), newest diff
        /// first. Read-only feed for the Library Legacy-Drift reasons panel and
        /// the suite UI-Drift-Recovery drawer — no re-probe is triggered.
        /// </summary>
        public async Task<List<UiDriftReportEntity>> GetDriftReportsAsync(long projectId, int top)
        {
            var parameters = new DbParameter[]
            {
                new SqlParameter("@ProjectId", projectId),
                new SqlParameter("@Top", top),
            };
            var rows = await this.BaseRepository().FindList<UiDriftReportEntity>(
                BuildDriftReportsSql(), parameters);
            return rows.ToList();
        }

        /// <summary>
        /// Count the project's non-deleted cases by drift verdict:
        /// Drifted = UiDriftStatus == 'drifted'; NotDrifted = everything else
        /// (clean / not_checked / null / empty — SQL NULL never equals 'drifted').
        /// </summary>
        public async Task<UiDriftStatusCountResponse> GetUiDriftStatusCountsAsync(long projectId)
        {
            var parameters = new DbParameter[]
            {
                new SqlParameter("@ProjectId", projectId),
                new SqlParameter("@Drifted", "drifted"),
            };
            var rows = await this.BaseRepository().FindList<UiDriftStatusCountRow>(
                BuildUiDriftStatusCountSql(), parameters);
            var row = rows?.FirstOrDefault();
            return new UiDriftStatusCountResponse
            {
                Drifted = row?.Drifted ?? 0,
                NotDrifted = row?.NotDrifted ?? 0,
            };
        }

        /// <summary>
        /// Read SQL for GetDriftReportsAsync. Internal static for unit tests —
        /// pins the project + non-deleted scope and the newest-diff-first
        /// ordering (DetectedAt DESC, Id DESC as the deterministic tie-break).
        /// </summary>
        internal static string BuildDriftReportsSql()
        {
            return @"SELECT TOP (@Top) *
                     FROM [dbo].[UiDriftReportEntity]
                     WHERE ProjectId = @ProjectId
                       AND ISNULL(BaseIsDelete, 0) = 0
                     ORDER BY DetectedAt DESC, Id DESC";
        }

        /// <summary>
        /// Count SQL for GetUiDriftStatusCountsAsync. Internal static for unit
        /// tests — pins the classification rule (NOT-drifted = SQL NULL +
        /// anything != 'drifted') and the non-deleted scope.
        /// </summary>
        internal static string BuildUiDriftStatusCountSql()
        {
            return @"SELECT SUM(CASE WHEN UiDriftStatus = @Drifted THEN 1 ELSE 0 END) AS Drifted,
                            SUM(CASE WHEN UiDriftStatus = @Drifted THEN 0 ELSE 1 END) AS NotDrifted
                     FROM [dbo].[TestCaseEntity]
                     WHERE ProjectId = @ProjectId
                       AND ISNULL(BaseIsDelete, 0) = 0";
        }

        /// <summary>
        /// Version-scoped drift triage summary (spec:
        /// versioned-baseline-drift-triage) over non-deleted cases, computed
        /// purely from UiDriftStatus + DriftBaselineVersion (no census diffing):
        ///   Changed    = status = 'changed' AND DriftBaselineVersion = @Version
        ///   Drifted    = status = 'drifted' AND DriftBaselineVersion = @Version
        ///                (legacy mask-source verdict — surfaced separately so it
        ///                can never zero out or blur the changed bucket)
        ///   Unchanged  = status = 'unchanged' AND DriftBaselineVersion = @Version
        ///   NotChecked = all remaining non-deleted cases (no verdict at this version)
        ///   VersionDistortion = a drift report row exists with
        ///                VersionPrev == VersionLatest == @Version (non-empty),
        ///                i.e. "code changed but version not bumped".
        /// </summary>
        public async Task<DriftVersionSummaryResponse> GetDriftVersionSummaryAsync(long projectId, string version)
        {
            var parameters = new DbParameter[]
            {
                new SqlParameter("@ProjectId", projectId),
                new SqlParameter("@Version", version ?? string.Empty),
                new SqlParameter("@Changed", "changed"),
                new SqlParameter("@Drifted", "drifted"),
                new SqlParameter("@Unchanged", "unchanged"),
            };
            var rows = await this.BaseRepository().FindList<DriftVersionSummaryRow>(
                BuildDriftVersionSummarySql(), parameters);
            var row = rows?.FirstOrDefault();

            var distortionParams = new DbParameter[]
            {
                new SqlParameter("@ProjectId", projectId),
                new SqlParameter("@Version", version ?? string.Empty),
            };
            var distortionRows = await this.BaseRepository().FindList<VersionDistortionRow>(
                BuildVersionDistortionSql(), distortionParams);

            return new DriftVersionSummaryResponse
            {
                Changed = row?.Changed ?? 0,
                Drifted = row?.Drifted ?? 0,
                Unchanged = row?.Unchanged ?? 0,
                NotChecked = row?.NotChecked ?? 0,
                VersionDistortion = (distortionRows?.FirstOrDefault()?.Distortion ?? 0) == 1,
            };
        }

        /// <summary>
        /// Count SQL for GetDriftVersionSummaryAsync. Internal static for unit
        /// tests — pins the version-scoped classification rule (legacy 'drifted'
        /// is its own bucket, never merged into changed; not_checked = everything
        /// without a changed/drifted/unchanged verdict at the given version) and
        /// the non-deleted scope.
        /// </summary>
        internal static string BuildDriftVersionSummarySql()
        {
            return @"SELECT SUM(CASE WHEN UiDriftStatus = @Changed
                                        AND ISNULL(DriftBaselineVersion, '') = @Version
                                     THEN 1 ELSE 0 END) AS Changed,
                            SUM(CASE WHEN UiDriftStatus = @Drifted
                                        AND ISNULL(DriftBaselineVersion, '') = @Version
                                     THEN 1 ELSE 0 END) AS Drifted,
                            SUM(CASE WHEN UiDriftStatus = @Unchanged
                                        AND ISNULL(DriftBaselineVersion, '') = @Version
                                     THEN 1 ELSE 0 END) AS Unchanged,
                            SUM(CASE WHEN NOT (UiDriftStatus IN (@Changed, @Drifted)
                                        AND ISNULL(DriftBaselineVersion, '') = @Version)
                                        AND NOT (UiDriftStatus = @Unchanged
                                        AND ISNULL(DriftBaselineVersion, '') = @Version)
                                     THEN 1 ELSE 0 END) AS NotChecked
                     FROM [dbo].[TestCaseEntity]
                     WHERE ProjectId = @ProjectId
                       AND ISNULL(BaseIsDelete, 0) = 0";
        }

        /// <summary>
        /// Distortion SQL for GetDriftVersionSummaryAsync — a same-version diff
        /// (VersionPrev == VersionLatest, non-empty) means the live UI changed
        /// while the FE version string did not. Internal static for unit tests.
        /// </summary>
        internal static string BuildVersionDistortionSql()
        {
            return @"SELECT CASE WHEN EXISTS (
                           SELECT 1 FROM [dbo].[UiDriftReportEntity]
                           WHERE ProjectId = @ProjectId
                             AND ISNULL(BaseIsDelete, 0) = 0
                             AND ISNULL(VersionPrev, '') <> ''
                             AND VersionPrev = VersionLatest
                             AND VersionLatest = @Version
                       ) THEN 1 ELSE 0 END AS Distortion";
        }

        /// <summary>
        /// Version master (master-data revision): all version master rows of a
        /// project (oldest first — V1, V2, ...). The list is tiny (one row per
        /// known baseline version), so consumers resolve codes/names in memory.
        /// </summary>
        public async Task<List<DriftVersionMasterEntity>> GetVersionMastersAsync(long projectId)
        {
            var expression = LinqExtensions.True<DriftVersionMasterEntity>()
                .And(m => m.ProjectId == projectId);
            var list = await this.BaseRepository().FindList(expression);
            return list
                .OrderBy(m => m.Id)
                .ToList();
        }

        /// <summary>Single version master row by id (null when missing/deleted).</summary>
        public async Task<DriftVersionMasterEntity> GetVersionMasterAsync(long id)
        {
            var expression = LinqExtensions.True<DriftVersionMasterEntity>()
                .And(m => m.Id == id)
                .And(m => m.BaseIsDelete == 0);
            var list = await this.BaseRepository().FindList(expression);
            return list.FirstOrDefault();
        }
        #endregion

        #region 提交数据

        /// <summary>Bulk-insert census snapshot rows (base fields must already be stamped).</summary>
        public async Task<int> InsertSnapshotsAsync(List<DomCensusSnapshotEntity> entities)
        {
            return await this.BaseRepository().Insert(entities);
        }

        /// <summary>Bulk-insert drift report rows (base fields must already be stamped).</summary>
        public async Task<int> InsertDriftReportsAsync(List<UiDriftReportEntity> entities)
        {
            return await this.BaseRepository().Insert(entities);
        }

        /// <summary>
        /// Insert one version master row (base fields must already be stamped
        /// via entity.Create() — Id / timestamps / BaseIsDelete).
        /// </summary>
        public async Task<int> InsertVersionMasterAsync(DriftVersionMasterEntity entity)
        {
            return await this.BaseRepository().Insert(entity);
        }

        /// <summary>
        /// Narrow update of the version master EDITABLE columns only —
        /// VersionCode is immutable (stable proxy key: census rows and case
        /// verdicts keep pointing at the same version), ProjectId never moves,
        /// Source records where the row came from. Direct SQL bypasses the
        /// optimistic-lock check like ExecuteUiDriftStatusUpdateAsync.
        /// Returns rows affected (0 = unknown id).
        /// </summary>
        public async Task<int> ExecuteVersionMasterUpdateAsync(
            long id, string displayName, bool confirmed, string remark)
        {
            string sql = @"UPDATE [dbo].[DriftVersionMasterEntity]
                           SET DisplayName = @DisplayName,
                               Confirmed = @Confirmed,
                               Remark = @Remark,
                               BaseModifyTime = GETDATE()
                           WHERE Id = @Id";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@DisplayName", (object)displayName ?? DBNull.Value),
                new SqlParameter("@Confirmed", confirmed),
                new SqlParameter("@Remark", (object)remark ?? DBNull.Value),
                new SqlParameter("@Id", id),
            };
            return await this.BaseRepository().ExecuteBySql(sql, parameters);
        }

        /// <summary>
        /// Narrow update: only the drift verdict columns + BaseModifyTime —
        /// never touches other fields (spec contract), direct SQL bypasses the
        /// optimistic-lock check like UpdatePrecheckResultsBatchAsync.
        /// An empty/null driftBaselineVersion keeps the row's existing
        /// DriftBaselineVersion (never overwritten with an empty value).
        /// Returns rows affected (0 = unknown TestCaseId).
        /// </summary>
        public async Task<int> ExecuteUiDriftStatusUpdateAsync(
            long testCaseId, string uiDriftStatus, string uiDriftDetail, string driftBaselineVersion)
        {
            string sql = @"UPDATE [dbo].[TestCaseEntity]
                           SET UiDriftStatus = @UiDriftStatus,
                               UiDriftDetail = @UiDriftDetail,
                               DriftBaselineVersion = CASE
                                   WHEN @DriftBaselineVersion IS NULL OR @DriftBaselineVersion = ''
                                   THEN DriftBaselineVersion
                                   ELSE @DriftBaselineVersion END,
                               BaseModifyTime = GETDATE()
                           WHERE Id = @Id";
            var parameters = new DbParameter[]
            {
                new SqlParameter("@UiDriftStatus", (object)uiDriftStatus ?? DBNull.Value),
                new SqlParameter("@UiDriftDetail", (object)uiDriftDetail ?? DBNull.Value),
                new SqlParameter("@DriftBaselineVersion", (object)driftBaselineVersion ?? DBNull.Value),
                new SqlParameter("@Id", testCaseId),
            };
            return await this.BaseRepository().ExecuteBySql(sql, parameters);
        }
        #endregion

        #region 私有方法

        /// <summary>Row DTO for the drift-status count aggregate (SUM maps to int?).</summary>
        private class UiDriftStatusCountRow
        {
            public int? Drifted { get; set; }
            public int? NotDrifted { get; set; }
        }

        /// <summary>Row DTO for the version-scoped drift summary aggregate (SUM maps to int?).</summary>
        private class DriftVersionSummaryRow
        {
            public int? Changed { get; set; }
            public int? Drifted { get; set; }
            public int? Unchanged { get; set; }
            public int? NotChecked { get; set; }
        }

        /// <summary>Row DTO for the version-distortion EXISTS probe (1 = distortion).</summary>
        private class VersionDistortionRow
        {
            public int? Distortion { get; set; }
        }
        #endregion
    }
}
