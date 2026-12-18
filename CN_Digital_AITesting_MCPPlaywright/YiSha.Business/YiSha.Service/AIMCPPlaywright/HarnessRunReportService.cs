using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util.Extension;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// spec: harness-business-content-persist-to-db Task 5 + EF-migration
    ///
    /// HarnessRunReportService — DB persistence layer for
    /// HarnessRunReportEntity. Python pipeline writes the report row via
    /// POST /api/Harness/SaveReport → this service's UpsertByRunGuidAsync
    /// (EF Core, replaces raw SQL MERGE).
    /// </summary>
    public class HarnessRunReportService : RepositoryFactory
    {
        /// <summary>
        /// Get the latest FULL pipeline run report for a project, ordered by
        /// ReportTime DESC. Returns null when no report exists in DB for
        /// this project.
        ///
        /// P-Fix-StageMapCaseRunShadowing (2026-09-02): case-level runs
        /// (RunCase / RunSuite / RunStage — triggered automatically during
        /// batch execution via OrchestratorEngine.TriggerHarnessStandardizeAsync)
        /// also save report rows. Those rows must NOT shadow the latest full
        /// run's Stage Map, so only rows with RunType == "full" (or legacy
        /// null/empty, written before the column existed) are considered.
        /// </summary>
        public virtual async Task<HarnessRunReportEntity> GetLatestByProjectAsync(long projectId)
        {
            if (projectId <= 0) return null;
            var list = await this.BaseRepository()
                .FindList<HarnessRunReportEntity>(x =>
                    x.ProjectId == projectId
                    && x.BaseIsDelete == 0
                    && (x.RunType == null || x.RunType == "" || x.RunType == "full"));
            return list
                .OrderByDescending(x => x.ReportTime)
                .FirstOrDefault();
        }

        /// <summary>
        /// Get a specific report by RunGuid. Returns null if not found.
        /// Used by the frontend RunHistoryCard to drill down into a past run.
        /// </summary>
        public virtual async Task<HarnessRunReportEntity> GetByRunGuidAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return null;
            var list = await this.BaseRepository()
                .FindList<HarnessRunReportEntity>(x =>
                    x.RunGuid == runGuid
                    && x.BaseIsDelete == 0);
            return list.FirstOrDefault();
        }

        /// <summary>
        /// List recent reports for a project (for the RunHistoryCard).
        /// Returns at most `limit` rows ordered by ReportTime DESC.
        /// </summary>
        public virtual async Task<List<HarnessRunReportEntity>> ListRecentAsync(
            long projectId, int limit = 10)
        {
            if (projectId <= 0) return new List<HarnessRunReportEntity>();
            var list = await this.BaseRepository()
                .FindList<HarnessRunReportEntity>(x =>
                    x.ProjectId == projectId
                    && x.BaseIsDelete == 0);
            return list
                .OrderByDescending(x => x.ReportTime)
                .Take(limit)
                .ToList();
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db EF-migration
        ///
        /// Upsert a report by RunGuid (EF Core). Replaces the Python-side
        /// direct SQL MERGE in pipeline_run_report._upsert_report_to_db —
        /// Python now calls POST /api/Harness/SaveReport which delegates
        /// to this method. All DB writes go through EF Core (no raw SQL).
        ///
        /// Behavior:
        ///   - If a row with the same RunGuid exists → update fields + Modify()
        ///   - Else → Insert a new row with Create()
        /// </summary>
        public virtual async Task<bool> UpsertByRunGuidAsync(HarnessRunReportEntity entity)
        {
            if (entity == null || string.IsNullOrEmpty(entity.RunGuid))
                return false;

            var existing = await GetByRunGuidAsync(entity.RunGuid);
            if (existing != null)
            {
                // Update existing row — preserve Id + BaseCreateTime
                existing.ProjectId = entity.ProjectId;
                existing.StagesJson = entity.StagesJson;
                existing.GeneratedCount = entity.GeneratedCount;
                existing.ValidatedCount = entity.ValidatedCount;
                existing.ImportedCount = entity.ImportedCount;
                existing.DroppedCount = entity.DroppedCount;
                existing.OverallStatus = entity.OverallStatus;
                // P-Fix-StageMapCaseRunShadowing: propagate run scope
                // ("full" vs "case") so GetLatestByProjectAsync can filter.
                existing.RunType = entity.RunType;
                existing.ReportTime = entity.ReportTime;
                await existing.Modify();
                await this.BaseRepository().Update<HarnessRunReportEntity>(existing);
                return true;
            }
            // Insert new row
            await entity.Create();
            await this.BaseRepository().Insert<HarnessRunReportEntity>(entity);
            return true;
        }
    }
}
