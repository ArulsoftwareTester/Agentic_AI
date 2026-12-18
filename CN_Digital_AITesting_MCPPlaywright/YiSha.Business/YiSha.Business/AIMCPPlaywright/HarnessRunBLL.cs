using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// spec: harness-business-content-persist-to-db Task 3
    ///
    /// HarnessRunBLL — DB persistence facade for pipeline run history.
    ///
    /// Why this exists:
    /// The original HarnessBLL stored run state in a static in-memory
    /// ConcurrentDictionary. That worked for live log streaming but had
    /// three problems solved by persisting to HarnessRunEntity:
    ///   1. Backend restart loses all run history (users see "not_found").
    ///   2. Machine B cannot see runs started on machine A.
    ///   3. Frontend "Run History" list is empty after backend restart.
    ///
    /// Role split (per spec §What Changes):
    ///   - HarnessBLL      : still owns the in-memory dict for live subprocess
    ///                       handles + log buffers (subprocess affinity).
    ///   - HarnessRunBLL   : owns the DB row lifecycle (Insert/Update/Get).
    ///   - HarnessBLL calls HarnessRunBLL at 4 points:
    ///       (1) StartPipeline entry        → InsertRun (status="running")
    ///       (2) process.Start() succeeded  → UpdateSubprocessPid
    ///       (3) process.Exited handler     → UpdateRunStatus (success|failed)
    ///       (4) StartPipeline catch block  → UpdateRunStatus (failed, error)
    ///   - HarnessBLL.GetStatus falls back to HarnessRunBLL.GetRun when the
    ///     in-memory dict misses (cross-machine / post-restart scenario).
    ///
    /// Failure handling:
    /// All DB operations are best-effort and non-blocking. A DB write failure
    /// logs a warning but does NOT prevent the pipeline from starting — the
    /// in-memory dict is still the source of truth for live subprocess handles.
    /// DB is the durable truth for status / exitCode / timing.
    /// </summary>
    public class HarnessRunBLL
    {
        private readonly HarnessRunService _service;
        private readonly ProjectBLL _projectBLL;

        public HarnessRunBLL() : this(null, null) { }

        /// <summary>Test hook: allow injecting mock service + project BLL.</summary>
        internal HarnessRunBLL(HarnessRunService service, ProjectBLL projectBLL = null)
        {
            _service = service ?? new HarnessRunService();
            _projectBLL = projectBLL ?? new ProjectBLL();
        }

        #region Insert

        /// <summary>
        /// Insert a new pipeline run row BEFORE the subprocess starts.
        /// Called by HarnessBLL.StartPipeline at the very beginning.
        ///
        /// Sets status="running", SubprocessPid=null. After subprocess.Start()
        /// succeeds, HarnessBLL calls UpdateSubprocessPid to fill it in.
        ///
        /// projectId resolution: projectSlug → ProjectEntity.Name →
        /// normalize → match → return Id. If no match, projectId=0 (row still
        /// inserted — pipeline must not be blocked by a DB lookup failure).
        /// </summary>
        public virtual async Task InsertRunAsync(
            string runGuid,
            string projectSlug,
            string mode,
            string fromStage,
            bool llmAugmented,
            bool skipRuntimeProbe,
            bool skipPrecheck,
            bool skipSelfVerify)
        {
            var projectId = await ResolveProjectIdAsync(projectSlug);
            var entity = new HarnessRunEntity
            {
                RunGuid = runGuid,
                ProjectId = projectId,
                Status = "running",
                StartedAt = DateTime.UtcNow,
                Mode = string.IsNullOrEmpty(mode) ? "source-driven" : mode,
                FromStage = fromStage,
                LlmAugmented = llmAugmented,
                SkipRuntimeProbe = skipRuntimeProbe,
                SkipPrecheck = skipPrecheck,
                SkipSelfVerify = skipSelfVerify,
                LlmArtifactsCount = 0,
                SubprocessPid = null,
                Error = null,
            };
            await _service.InsertRunAsync(entity);
            LogHelper.Info(
                $"[HarnessRunBLL.InsertRun] DB row inserted — runGuid={runGuid}, "
                + $"projectSlug={projectSlug}, projectId={projectId}, mode={entity.Mode}, "
                + $"llmAugmented={llmAugmented}");
        }

        #endregion

        #region Update

        /// <summary>
        /// Update SubprocessPid after process.Start() succeeded.
        /// Called by HarnessBLL.StartPipeline right after process.Start()
        /// + BeginOutputReadLine + BeginErrorReadLine.
        /// </summary>
        public virtual async Task UpdateSubprocessPidAsync(string runGuid, int subprocessPid)
        {
            try
            {
                await _service.UpdateSubprocessPidAsync(runGuid, subprocessPid);
                LogHelper.Info(
                    $"[HarnessRunBLL.UpdateSubprocessPid] DB updated — runGuid={runGuid}, "
                    + $"pid={subprocessPid}");
            }
            catch (Exception ex)
            {
                // Non-blocking — pipeline still runs with in-memory state.
                LogHelper.Warn(
                    $"[HarnessRunBLL.UpdateSubprocessPid] DB update FAILED (non-blocking) — "
                    + $"runGuid={runGuid}, pid={subprocessPid}, error={ex.Message}");
            }
        }

        /// <summary>
        /// Update run status / exit code / error after subprocess exits
        /// OR after subprocess start failed (catch block).
        ///
        /// Called from 3 sites:
        ///   - process.Exited handler: status="success"|"failed",
        ///     exitCode=process.ExitCode, error=null
        ///   - StartPipeline catch block: status="failed",
        ///     exitCode=-1, error=ex.Message
        ///   - HarnessBLL.Cancel: status="cancelled", exitCode=null, error=null
        /// </summary>
        public virtual async Task UpdateRunStatusAsync(
            string runGuid, string status, int? exitCode, string error)
        {
            try
            {
                await _service.UpdateRunStatusAsync(runGuid, status, exitCode, error);
                LogHelper.Info(
                    $"[HarnessRunBLL.UpdateRunStatus] DB updated — runGuid={runGuid}, "
                    + $"status={status}, exitCode={exitCode?.ToString() ?? "(null)"}, "
                    + $"errorLen={error?.Length ?? 0}");
            }
            catch (Exception ex)
            {
                // Non-blocking — in-memory state already updated, just DB lagged.
                LogHelper.Warn(
                    $"[HarnessRunBLL.UpdateRunStatus] DB update FAILED (non-blocking) — "
                    + $"runGuid={runGuid}, status={status}, error={ex.Message}");
            }
        }

        /// <summary>
        /// Mark a run as "abandoned" — the backend process that started it
        /// is no longer alive (e.g. backend restart). Called by
        /// HarnessBLL.GetStatus when in-memory registry misses but DB shows
        /// status="running".
        ///
        /// This prevents the frontend from showing a stuck "running" state
        /// forever after a backend restart. The user sees "abandoned" and
        /// understands the run was orphaned.
        /// </summary>
        public virtual async Task MarkAbandonedAsync(string runGuid, string reason)
        {
            try
            {
                await _service.MarkAbandonedAsync(runGuid, reason);
                LogHelper.Info(
                    $"[HarnessRunBLL.MarkAbandoned] DB updated — runGuid={runGuid}, "
                    + $"reason={reason}");
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[HarnessRunBLL.MarkAbandoned] DB update FAILED (non-blocking) — "
                    + $"runGuid={runGuid}, error={ex.Message}");
            }
        }

        #endregion

        #region Read

        /// <summary>
        /// Get a run by RunGuid. Returns null if not found in DB.
        /// Called by HarnessBLL.GetStatus as DB fallback when the
        /// in-memory registry misses (cross-machine / post-restart).
        /// </summary>
        public virtual async Task<HarnessRunEntity> GetRunAsync(string runGuid)
        {
            return await _service.GetByRunGuidAsync(runGuid);
        }

        /// <summary>
        /// List recent runs for a project, ordered by BaseCreateTime DESC.
        /// Drives the frontend RunHistoryCard.
        /// </summary>
        public virtual async Task<List<HarnessRunEntity>> ListRecentRunsAsync(long projectId, int limit = 10)
        {
            return await _service.ListRecentRunsAsync(projectId, limit);
        }

        #endregion

        #region Helpers

        /// <summary>
        /// Resolve a project slug to a numeric ProjectId by matching against
        /// ProjectEntity.Name (normalized to lowercase + underscore).
        ///
        /// spec: harness-business-content-persist-to-db Task 7
        /// Made public so HarnessBLL can resolve project_id for quarantine
        /// dual-write (DB + local JSON). Returns 0 when no match — caller
        /// must handle 0 as "DB write skipped" (non-blocking).
        ///
        /// Note: ProjectEntity.Name is the display name (e.g. "Testing Coworker").
        /// The slug is the normalized form (lowercase + underscore). We use the
        /// same normalization as CapabilityGapBLL.NormalizeProjectName to match.
        /// </summary>
        public virtual async Task<long> ResolveProjectIdAsync(string projectSlug)
        {
            if (string.IsNullOrEmpty(projectSlug)) return 0;
            try
            {
                var listResult = await _projectBLL.GetList(null);
                if (listResult?.Data == null) return 0;
                foreach (var project in listResult.Data)
                {
                    var normalized = NormalizeProjectName(project.Name ?? "");
                    if (string.Equals(normalized, projectSlug, StringComparison.OrdinalIgnoreCase))
                    {
                        return project.Id ?? 0;
                    }
                }
                LogHelper.Warn(
                    $"[HarnessRunBLL.ResolveProjectIdAsync] No ProjectEntity matched slug "
                    + $"'{projectSlug}' — projectId=0 (row still inserted; pipeline not blocked)");
                return 0;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[HarnessRunBLL.ResolveProjectIdAsync] FAILED for slug '{projectSlug}' "
                    + $"(non-blocking): {ex.Message}");
                return 0;
            }
        }

        /// <summary>
        /// Project name normalization — delegates to the canonical simple-rule
        /// implementation ProjectService.NormalizeProjectName
        /// (lowercase + spaces→underscores). Used to match the slug passed by
        /// the frontend against ProjectEntity.Name (display name).
        /// P-Fix-CopyDrift: was a private copy of the rule — 7 scattered copies
        /// drifted historically (stale docs in PrecheckRerunBLL still described
        /// the old first-word truncation). Consolidated onto one canonical.
        /// </summary>
        private static string NormalizeProjectName(string name)
            => ProjectService.NormalizeProjectName(name);

        #endregion
    }
}
