using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// spec: harness-business-content-persist-to-db Task 3
    ///
    /// HarnessRunService — DB persistence layer for HarnessRunEntity.
    /// Replaces the in-memory ConcurrentDictionary in HarnessBLL as the
    /// source of truth for pipeline run status, so that:
    ///   - Backend restart does not lose run history.
    ///   - Cross-machine visibility: machine B can see runs started on
    ///     machine A by reading from the shared DB.
    ///
    /// The in-memory dict in HarnessBLL remains as a per-process cache
    /// for live subprocess handles + log buffers; DB is the durable truth
    /// for status / exitCode / timing fields.
    /// </summary>
    public class HarnessRunService : RepositoryFactory
    {
        #region Insert / Update

        /// <summary>
        /// Insert a new pipeline run row. Called by HarnessBLL.StartPipeline
        /// BEFORE the subprocess starts (status="running", SubprocessPid=null).
        /// After subprocess starts, call UpdateSubprocessPid.
        /// </summary>
        public virtual async Task InsertRunAsync(HarnessRunEntity entity)
        {
            if (string.IsNullOrEmpty(entity.Status))
            {
                entity.Status = "running";
            }
            if (string.IsNullOrEmpty(entity.Mode))
            {
                entity.Mode = "source-driven";
            }
            await entity.Create();
            await this.BaseRepository().Insert<HarnessRunEntity>(entity);
        }

        /// <summary>
        /// Update SubprocessPid after the OS process has started.
        /// Called by HarnessBLL.StartPipeline after process.Start() succeeds.
        /// </summary>
        public virtual async Task UpdateSubprocessPidAsync(string runGuid, int subprocessPid)
        {
            var entity = await GetByRunGuidAsync(runGuid);
            if (entity == null) return;
            entity.SubprocessPid = subprocessPid;
            await entity.Modify();
            await this.BaseRepository().Update<HarnessRunEntity>(entity);
        }

        /// <summary>
        /// Update run status / exit code / error message.
        /// Called by:
        ///   - HarnessBLL subprocess.Exited handler (status="success"|"failed",
        ///     exitCode=process.ExitCode, error=null)
        ///   - HarnessBLL.StartPipeline catch block (status="failed",
        ///     exitCode=-1, error=ex.Message, FinishedAt=now)
        ///   - HarnessBLL.Cancel (status="cancelled", FinishedAt=now)
        /// </summary>
        public virtual async Task UpdateRunStatusAsync(
            string runGuid, string status, int? exitCode, string error)
        {
            var entity = await GetByRunGuidAsync(runGuid);
            if (entity == null) return;
            entity.Status = status;
            if (exitCode.HasValue)
            {
                entity.ExitCode = exitCode.Value;
            }
            if (!string.IsNullOrEmpty(error))
            {
                entity.Error = error;
            }
            // Terminal states set FinishedAt (idempotent — if already set to
            // a real timestamp, keep the earlier one for accurate duration
            // calc).
            // CRITICAL: do NOT use `!entity.FinishedAt.HasValue` — the DB
            // column is DATETIME2 NULL, but some legacy rows have FinishedAt
            // stored as 1970-01-01 (Unix epoch, inserted before Task 3 fix).
            // `DateTime?` with value 1970-01-01 HasValue=true, so the guard
            // would skip setting the real timestamp, leaving 1970-01-01
            // forever. Instead we check if FinishedAt is null OR equals the
            // sentinel epoch/min-value — those mean "not really finished yet".
            if (status == "success" || status == "failed" || status == "cancelled"
                || status == "abandoned")
            {
                if (!entity.FinishedAt.HasValue
                    || entity.FinishedAt == default(DateTime)
                    || entity.FinishedAt == new DateTime(1970, 1, 1))
                {
                    entity.FinishedAt = DateTime.UtcNow;
                }
            }
            await entity.Modify();
            await this.BaseRepository().Update<HarnessRunEntity>(entity);
        }

        /// <summary>
        /// Mark a DB row as "abandoned" — the backend process that started
        /// the run is no longer alive (e.g. backend restart). Called by
        /// HarnessBLL.GetStatus when the in-memory registry misses but DB
        /// shows status="running". The row is updated to "abandoned" so
        /// the frontend can show "this run was orphaned by a backend restart"
        /// instead of stuck "running" forever.
        /// </summary>
        public virtual async Task MarkAbandonedAsync(string runGuid, string reason)
        {
            var entity = await GetByRunGuidAsync(runGuid);
            if (entity == null) return;
            // Only mark abandoned if currently running — do not overwrite
            // terminal states set by the original process before it died.
            if (entity.Status != "running") return;
            entity.Status = "abandoned";
            entity.Error = reason;
            // Same sentinel-epoch guard as UpdateRunStatusAsync — legacy rows
            // may have FinishedAt=1970-01-01 (not NULL), which HasValue=true.
            if (!entity.FinishedAt.HasValue
                || entity.FinishedAt == default(DateTime)
                || entity.FinishedAt == new DateTime(1970, 1, 1))
            {
                entity.FinishedAt = DateTime.UtcNow;
            }
            await entity.Modify();
            await this.BaseRepository().Update<HarnessRunEntity>(entity);
        }

        #endregion

        #region Read

        /// <summary>Get a run by its RunGuid. Returns null if not found.</summary>
        public virtual async Task<HarnessRunEntity> GetByRunGuidAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return null;
            return await this.BaseRepository()
                .FindEntity<HarnessRunEntity>(x => x.RunGuid == runGuid
                    && x.BaseIsDelete == 0);
        }

        /// <summary>
        /// List recent runs for a project, ordered by BaseCreateTime DESC.
        /// Drives the frontend RunHistoryCard.
        /// </summary>
        public virtual async Task<List<HarnessRunEntity>> ListRecentRunsAsync(long projectId, int limit = 10)
        {
            var expression = LinqExtensions.True<HarnessRunEntity>();
            expression = expression.And(x => x.BaseIsDelete == 0);
            if (projectId > 0)
            {
                expression = expression.And(x => x.ProjectId == projectId);
            }
            var list = await this.BaseRepository().FindList(expression);
            return list
                .OrderByDescending(x => x.BaseCreateTime ?? DateTime.MinValue)
                .Take(limit)
                .ToList();
        }

        #endregion
    }
}
