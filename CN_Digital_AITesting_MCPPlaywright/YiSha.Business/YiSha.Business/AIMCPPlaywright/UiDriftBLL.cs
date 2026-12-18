using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// UI-drift auto-detection (spec: ui-drift-auto-detection): business
    /// layer for the DOM census / drift report loop.
    ///
    /// Flow (driven by the Python pipeline stages):
    ///   1. Census probe runs against the live deployed app →
    ///      POST /TestCase/ImportDomCensusSnapshot (one batch).
    ///   2. Batch list / rows are read back via GetDomCensusBatches /
    ///      GetDomCensusSnapshotList to diff prev vs latest.
    ///   3. Detected changes → POST /TestCase/SaveUiDriftReport.
    ///   4. Affected cases → POST /TestCase/UpdateUiDriftStatus
    ///      (narrow update: only UiDriftStatus/UiDriftDetail + BaseModifyTime).
    ///   5. Library page reads the summary via GET /TestCase/GetUiDriftStatusCount
    ///      and filters the case list with the UiDriftStatus param.
    ///
    /// Testability: DB access goes through the UiDriftService and virtual
    /// hooks (ExecuteUiDriftStatusUpdateAsync) so tests can subclass without a
    /// real DB. Request → entity mapping lives in internal static builders.
    /// </summary>
    public class UiDriftBLL
    {
        private readonly UiDriftService _uiDriftService;

        public UiDriftBLL() : this(null) { }

        public UiDriftBLL(UiDriftService uiDriftService = null)
        {
            _uiDriftService = uiDriftService ?? new UiDriftService();
        }

        #region 获取数据

        /// <summary>
        /// Distinct census batches of a project (newest first), top N.
        /// Version master (master-data revision): each row additionally
        /// carries VersionCode (the stable stamp) and VersionName (the formal
        /// display name resolved from DriftVersionMasterEntity — empty when
        /// the batch has no stamp or no master row yet).
        /// Backs GET /TestCase/GetDomCensusBatches.
        /// </summary>
        public virtual async Task<List<DomCensusBatchModel>> GetDomCensusBatchesAsync(long projectId, int top)
        {
            var batches = await _uiDriftService.GetBatchesAsync(projectId, top);
            if (batches.Count == 0)
            {
                return batches;
            }
            var nameByCode = await GetVersionNameByCodeAsync(projectId);
            foreach (var batch in batches)
            {
                var code = (batch.BaselineVersion ?? "").Trim();
                batch.VersionCode = code;
                batch.VersionName = nameByCode.TryGetValue(code, out var name) ? name : "";
            }
            return batches;
        }

        /// <summary>
        /// Page through all snapshot rows of one census batch.
        /// Backs POST /TestCase/GetDomCensusSnapshotList (Data rows + Total,
        /// mirroring the GetSuiteTestCasePageList response shape).
        /// </summary>
        public virtual async Task<TData<List<DomCensusSnapshotEntity>>> GetDomCensusSnapshotListAsync(
            DomCensusSnapshotListParam param, Pagination pagination)
        {
            var rows = await _uiDriftService.GetSnapshotPageList(param, pagination);
            return new TData<List<DomCensusSnapshotEntity>>
            {
                Data = rows,
                Total = pagination.TotalCount,
                Tag = 1,
            };
        }

        /// <summary>
        /// Project-level drift summary: Drifted = UiDriftStatus == "drifted";
        /// NotDrifted = clean + not_checked + null/empty. Non-deleted cases only.
        /// Backs GET /TestCase/GetUiDriftStatusCount.
        /// </summary>
        public virtual async Task<UiDriftStatusCountResponse> GetUiDriftStatusCountAsync(long projectId)
        {
            return await _uiDriftService.GetUiDriftStatusCountsAsync(projectId);
        }

        /// <summary>
        /// Latest page-level drift report rows (PageName / ElementLabel /
        /// ChangeType / Detail — the "why" behind drifted verdicts). Read-only:
        /// no census re-probe is triggered, the panel renders whatever the
        /// last SaveUiDriftReport persisted. Backs GET /TestCase/GetUiDriftReports.
        /// </summary>
        public virtual async Task<List<UiDriftReportEntity>> GetUiDriftReportsAsync(long projectId, int top)
        {
            return await _uiDriftService.GetDriftReportsAsync(projectId, top);
        }

        /// <summary>
        /// Version-scoped drift triage summary (changed / unchanged /
        /// not_checked + version_distortion) over non-deleted cases, computed
        /// purely from UiDriftStatus + DriftBaselineVersion.
        /// Version master (master-data revision): the ``version`` param may be
        /// a stable VersionCode OR the formal DisplayName (either matches);
        /// the response echoes the resolved VersionCode + VersionName. A raw
        /// legacy stamp with no master row still works (plain string compare).
        /// Backs GET /TestCase/GetDriftVersionSummary.
        /// </summary>
        public virtual async Task<DriftVersionSummaryResponse> GetDriftVersionSummaryAsync(
            long projectId, string version)
        {
            var masters = await _uiDriftService.GetVersionMastersAsync(projectId);
            var (code, name) = ResolveVersionParam(masters, version);
            if (string.IsNullOrEmpty(code))
            {
                // Home default resolution: an omitted version summarizes the
                // project's NEWEST STAMPED census batch (the same "newest
                // batch that HAS a stamp" rule Home.tsx applies) instead of
                // the not-initialized bucket. Only a project with no stamped
                // batch at all keeps summarizing the empty-stamp rows.
                var latestStamped = await ResolveLatestStampedVersionAsync(projectId);
                if (!string.IsNullOrEmpty(latestStamped))
                {
                    code = latestStamped;
                    name = masters
                        .Where(m => string.Equals((m.VersionCode ?? "").Trim(), code, StringComparison.OrdinalIgnoreCase))
                        .Select(m => (m.DisplayName ?? "").Trim())
                        .FirstOrDefault() ?? "";
                }
            }
            var summary = await _uiDriftService.GetDriftVersionSummaryAsync(projectId, code);
            summary.VersionCode = code;
            summary.VersionName = name;
            return summary;
        }

        /// <summary>
        /// VersionCode of the project's newest census batch that carries a
        /// non-empty BaselineVersion ("" when none is stamped) — Home's
        /// default-resolution rule. Virtual for tests. Bounded at the same
        /// top-N the Home card fetches (10 batches).
        /// </summary>
        protected internal virtual async Task<string> ResolveLatestStampedVersionAsync(long projectId)
        {
            var batches = await _uiDriftService.GetBatchesAsync(projectId, 10);
            return batches
                .Select(b => (b.BaselineVersion ?? "").Trim())
                .FirstOrDefault(v => v != "") ?? "";
        }

        /// <summary>
        /// Version master (master-data revision): all version rows of a
        /// project, oldest first. Backs GET /TestCase/GetDriftVersionMasterList.
        /// </summary>
        public virtual async Task<List<DriftVersionMasterModel>> GetDriftVersionMasterListAsync(long projectId)
        {
            var masters = await _uiDriftService.GetVersionMastersAsync(projectId);
            return masters.Select(MapMasterModel).ToList();
        }
        #endregion

        #region 提交数据

        /// <summary>
        /// Bulk-insert one census batch. Backs POST /TestCase/ImportDomCensusSnapshot.
        /// Returns the number of rows inserted.
        /// </summary>
        public virtual async Task<int> ImportDomCensusSnapshotAsync(ImportDomCensusSnapshotRequest request)
        {
            var entities = await BuildSnapshotEntitiesAsync(request);
            if (entities.Count == 0)
            {
                return 0;
            }
            await _uiDriftService.InsertSnapshotsAsync(entities);
            LogHelper.Info(
                $"[UiDrift] ImportDomCensusSnapshot — projectId={request.ProjectId}, " +
                $"batchId={request.BatchId}, imported={entities.Count}");
            return entities.Count;
        }

        /// <summary>
        /// Bulk-insert the diff between two census batches. Backs
        /// POST /TestCase/SaveUiDriftReport. Returns the number of rows saved.
        /// </summary>
        public virtual async Task<int> SaveUiDriftReportAsync(SaveUiDriftReportRequest request)
        {
            var entities = await BuildDriftReportEntitiesAsync(request);
            if (entities.Count == 0)
            {
                return 0;
            }
            await _uiDriftService.InsertDriftReportsAsync(entities);
            LogHelper.Info(
                $"[UiDrift] SaveUiDriftReport — projectId={request.ProjectId}, " +
                $"batchPrev={request.BatchIdPrev}, batchLatest={request.BatchIdLatest}, " +
                $"saved={entities.Count}");
            return entities.Count;
        }

        /// <summary>
        /// Bulk-write drift verdicts back to TestCaseEntity. Only the drift
        /// verdict columns (+ BaseModifyTime) are updated — other fields are
        /// never touched. An empty/null DriftBaselineVersion keeps the row's
        /// existing value. Backs POST /TestCase/UpdateUiDriftStatus.
        /// Returns the number of rows actually updated.
        /// </summary>
        public virtual async Task<int> UpdateUiDriftStatusAsync(UpdateUiDriftStatusRequest request)
        {
            int updated = 0;
            foreach (var u in request.Updates)
            {
                updated += await ExecuteUiDriftStatusUpdateAsync(
                    u.TestCaseId, u.UiDriftStatus, u.UiDriftDetail, u.DriftBaselineVersion);
            }
            LogHelper.Info($"[UiDrift] UpdateUiDriftStatus — {request.Updates.Count} update(s), updated={updated}");
            return updated;
        }

        /// <summary>
        /// Narrow per-case update hook (virtual for tests — mirrors
        /// PrecheckRerunBLL.ExecutePrecheckBatchUpdateAsync). Returns rows
        /// affected (0 = unknown TestCaseId).
        /// </summary>
        protected virtual Task<int> ExecuteUiDriftStatusUpdateAsync(
            long testCaseId, string uiDriftStatus, string uiDriftDetail, string driftBaselineVersion)
        {
            return _uiDriftService.ExecuteUiDriftStatusUpdateAsync(
                testCaseId, uiDriftStatus, uiDriftDetail, driftBaselineVersion);
        }

        /// <summary>
        /// Version master (master-data revision): return-or-create the master
        /// row for a raw version text. Backs POST /TestCase/ResolveDriftVersionMaster.
        ///
        /// rawVersion non-empty → match by DisplayName (formal name), then by
        /// VersionCode; create when missing (VersionCode = next auto number,
        /// DisplayName = rawVersion, Source = "pkg" — the census probe's
        /// package.json path). rawVersion empty → return the project's
        /// existing unconfirmed manual draft (empty DisplayName), create it
        /// when missing — the "version not known yet" placeholder that still
        /// yields a stable VersionCode for census stamping.
        /// </summary>
        public virtual async Task<DriftVersionMasterModel> ResolveDriftVersionMasterAsync(
            ResolveDriftVersionMasterRequest request)
        {
            var masters = await _uiDriftService.GetVersionMastersAsync(request.ProjectId);
            var raw = (request.RawVersion ?? "").Trim();
            var entity = ResolveMasterEntity(masters, raw);
            if (entity == null)
            {
                entity = new DriftVersionMasterEntity
                {
                    ProjectId = request.ProjectId,
                    VersionCode = NextVersionCode(masters),
                    DisplayName = raw,
                    Confirmed = false,
                    // Closed-set origin override (seed script passes "seed");
                    // default: "pkg" for a named version, "manual" for a draft.
                    Source = ResolveSource(raw, request.Source),
                    Remark = "",
                };
                await entity.Create();
                await _uiDriftService.InsertVersionMasterAsync(entity);
                LogHelper.Info(
                    $"[UiDrift] ResolveDriftVersionMaster created — projectId={request.ProjectId}, " +
                    $"code={entity.VersionCode}, source={entity.Source}, display='{entity.DisplayName}'");
            }
            return MapMasterModel(entity);
        }

        /// <summary>
        /// Version master (master-data revision): create (Id = 0) or update
        /// (Id &gt; 0) a master row. Only DisplayName / Confirmed / Remark are
        /// editable — VersionCode is allocated server-side and immutable
        /// (renaming the formal version name is THIS one-row edit; census rows
        /// and case verdicts keep their stable proxy key). Backs
        /// POST /TestCase/SaveDriftVersionMaster.
        /// </summary>
        public virtual async Task<DriftVersionMasterModel> SaveDriftVersionMasterAsync(
            SaveDriftVersionMasterRequest request)
        {
            if (request.Id > 0)
            {
                var entity = await _uiDriftService.GetVersionMasterAsync(request.Id);
                if (entity == null)
                {
                    throw new ArgumentException($"drift version master {request.Id} not found");
                }
                var displayName = (request.DisplayName ?? "").Trim();
                var confirmed = request.Confirmed ?? entity.Confirmed;
                var remark = request.Remark ?? "";
                await _uiDriftService.ExecuteVersionMasterUpdateAsync(
                    entity.Id.Value, displayName, confirmed, remark);
                LogHelper.Info(
                    $"[UiDrift] SaveDriftVersionMaster updated — id={entity.Id}, " +
                    $"code={entity.VersionCode}, display='{displayName}', confirmed={confirmed}");
                entity.DisplayName = displayName;
                entity.Confirmed = confirmed;
                entity.Remark = remark;
                return MapMasterModel(entity);
            }

            if (request.ProjectId <= 0)
            {
                throw new ArgumentException("projectId is required when creating a version master row");
            }
            var masters = await _uiDriftService.GetVersionMastersAsync(request.ProjectId);
            var created = new DriftVersionMasterEntity
            {
                ProjectId = request.ProjectId,
                VersionCode = NextVersionCode(masters),
                DisplayName = (request.DisplayName ?? "").Trim(),
                Confirmed = request.Confirmed ?? false,
                Source = "manual",
                Remark = request.Remark ?? "",
            };
            await created.Create();
            await _uiDriftService.InsertVersionMasterAsync(created);
            LogHelper.Info(
                $"[UiDrift] SaveDriftVersionMaster created — projectId={request.ProjectId}, " +
                $"code={created.VersionCode}, display='{created.DisplayName}'");
            return MapMasterModel(created);
        }
        #endregion

        #region 私有方法

        /// <summary>
        /// Map a census request to entities, stamping base fields via
        /// entity.Create() (Id / BaseCreateTime / BaseIsDelete / BaseModifyTime,
        /// per repo conventions). Internal static for unit tests.
        /// Every row is stamped with the baseline version it was captured
        /// against (spec: versioned-baseline-drift-triage): the item-level
        /// stamp wins, the request's batch-level stamp is the fallback.
        /// A row with no stamp at either level stays empty (legacy batch).
        /// </summary>
        internal static async Task<List<DomCensusSnapshotEntity>> BuildSnapshotEntitiesAsync(
            ImportDomCensusSnapshotRequest request)
        {
            var entities = new List<DomCensusSnapshotEntity>();
            if (request?.Items == null)
            {
                return entities;
            }
            var batchVersion = (request.BaselineVersion ?? "").Trim();
            foreach (var item in request.Items)
            {
                var entity = new DomCensusSnapshotEntity
                {
                    ProjectId = request.ProjectId,
                    BatchId = request.BatchId,
                    PageName = item.PageName,
                    Url = item.Url,
                    ElementLabel = item.ElementLabel,
                    ElementType = item.ElementType,
                    Visible = item.Visible,
                    Enabled = item.Enabled,
                    Count = item.Count,
                    InModal = item.InModal,
                    ProbeTime = request.ProbeTime,
                    BaselineVersion = !string.IsNullOrWhiteSpace(item.BaselineVersion)
                        ? item.BaselineVersion.Trim()
                        : batchVersion,
                };
                await entity.Create();
                entities.Add(entity);
            }
            return entities;
        }

        /// <summary>
        /// Map a drift-report request to entities (DetectedAt = server time),
        /// stamping base fields via entity.Create(). Internal static for unit tests.
        /// </summary>
        internal static async Task<List<UiDriftReportEntity>> BuildDriftReportEntitiesAsync(
            SaveUiDriftReportRequest request)
        {
            var entities = new List<UiDriftReportEntity>();
            if (request?.Items == null)
            {
                return entities;
            }
            DateTime detectedAt = DateTime.Now;
            foreach (var item in request.Items)
            {
                var entity = new UiDriftReportEntity
                {
                    ProjectId = request.ProjectId,
                    BatchIdPrev = request.BatchIdPrev,
                    BatchIdLatest = request.BatchIdLatest,
                    PageName = item.PageName,
                    ElementLabel = item.ElementLabel,
                    ChangeType = item.ChangeType,
                    Detail = item.Detail,
                    DetectedAt = detectedAt,
                };
                await entity.Create();
                entities.Add(entity);
            }
            return entities;
        }

        /// <summary>
        /// Version master code → formal display name map for a project
        /// (first row wins on the impossible duplicate-code case — the
        /// (ProjectId, VersionCode) unique index guarantees uniqueness).
        /// </summary>
        private async Task<Dictionary<string, string>> GetVersionNameByCodeAsync(long projectId)
        {
            var masters = await _uiDriftService.GetVersionMastersAsync(projectId);
            return masters
                .Where(m => !string.IsNullOrWhiteSpace(m.VersionCode))
                .GroupBy(m => m.VersionCode.Trim())
                .ToDictionary(g => g.Key, g => (g.First().DisplayName ?? "").Trim());
        }

        /// <summary>
        /// Resolve the GetDriftVersionSummary ``version`` param against the
        /// project's master rows: VersionCode match first, then DisplayName
        /// match (the param may be either). A param with no master row falls
        /// back to a raw compare (legacy stamps written before the master
        /// table existed). An empty param resolves to the "not initialized"
        /// bucket (empty DriftBaselineVersion rows). Internal static for
        /// unit tests.
        /// </summary>
        internal static Tuple<string, string> ResolveVersionParam(
            List<DriftVersionMasterEntity> masters, string versionParam)
        {
            var raw = (versionParam ?? "").Trim();
            if (string.IsNullOrEmpty(raw))
            {
                return Tuple.Create("", "");
            }
            var master = (masters ?? new List<DriftVersionMasterEntity>())
                .FirstOrDefault(m => string.Equals((m.VersionCode ?? "").Trim(), raw, StringComparison.OrdinalIgnoreCase))
                ?? (masters ?? new List<DriftVersionMasterEntity>())
                .FirstOrDefault(m => string.Equals((m.DisplayName ?? "").Trim(), raw, StringComparison.OrdinalIgnoreCase));
            return master == null
                ? Tuple.Create(raw, "")
                : Tuple.Create((master.VersionCode ?? "").Trim(), (master.DisplayName ?? "").Trim());
        }

        /// <summary>
        /// Find the master row an incoming raw version text already maps to.
        /// Non-empty raw → DisplayName match first (the formal name), then
        /// VersionCode. Empty raw → the project's unconfirmed manual draft
        /// row (empty DisplayName) so repeated unknown-version runs reuse the
        /// same placeholder. Internal static for unit tests.
        /// </summary>
        internal static DriftVersionMasterEntity ResolveMasterEntity(
            List<DriftVersionMasterEntity> masters, string rawVersion)
        {
            masters ??= new List<DriftVersionMasterEntity>();
            if (!string.IsNullOrEmpty(rawVersion))
            {
                return masters
                    .FirstOrDefault(m => string.Equals((m.DisplayName ?? "").Trim(), rawVersion, StringComparison.OrdinalIgnoreCase))
                    ?? masters.FirstOrDefault(m => string.Equals((m.VersionCode ?? "").Trim(), rawVersion, StringComparison.OrdinalIgnoreCase));
            }
            return masters.FirstOrDefault(m =>
                string.Equals((m.Source ?? "").Trim(), "manual", StringComparison.OrdinalIgnoreCase)
                && string.IsNullOrWhiteSpace(m.DisplayName)
                && !m.Confirmed);
        }

        /// <summary>
        /// Row origin for a ResolveDriftVersionMaster CREATED row (internal
        /// static for unit tests). A valid closed-set request override wins
        /// ("pkg" | "manual" | "seed", case-insensitive — the one-shot seed
        /// script passes "seed"); otherwise the default: "pkg" for a named
        /// version (the census probe's package.json path) and "manual" for an
        /// empty-raw draft row.
        /// </summary>
        internal static string ResolveSource(string rawVersion, string requestedSource)
        {
            var requested = (requestedSource ?? "").Trim();
            if (!string.IsNullOrEmpty(requested))
            {
                foreach (var allowed in new[] { "pkg", "manual", "seed" })
                {
                    if (string.Equals(requested, allowed, StringComparison.OrdinalIgnoreCase))
                    {
                        return allowed;
                    }
                }
            }
            return string.IsNullOrEmpty((rawVersion ?? "").Trim()) ? "manual" : "pkg";
        }

        /// <summary>
        /// Next free VersionCode for a project: highest existing "V&lt;n&gt;"
        /// numeric suffix + 1 ("V1" when the project has no master rows yet).
        /// Internal static for unit tests.
        /// </summary>
        internal static string NextVersionCode(List<DriftVersionMasterEntity> masters)
        {
            int max = 0;
            foreach (var m in masters ?? new List<DriftVersionMasterEntity>())
            {
                var code = (m.VersionCode ?? "").Trim();
                if (code.Length > 1
                    && (code[0] == 'V' || code[0] == 'v')
                    && int.TryParse(code.Substring(1), out var n)
                    && n > max)
                {
                    max = n;
                }
            }
            return $"V{max + 1}";
        }

        /// <summary>Entity → API model mapping (id as string-safe long).</summary>
        private static DriftVersionMasterModel MapMasterModel(DriftVersionMasterEntity entity)
        {
            return new DriftVersionMasterModel
            {
                Id = entity.Id ?? 0,
                ProjectId = entity.ProjectId,
                VersionCode = (entity.VersionCode ?? "").Trim(),
                DisplayName = (entity.DisplayName ?? "").Trim(),
                Confirmed = entity.Confirmed,
                Source = (entity.Source ?? "").Trim(),
                Remark = entity.Remark ?? "",
            };
        }
        #endregion
    }
}
