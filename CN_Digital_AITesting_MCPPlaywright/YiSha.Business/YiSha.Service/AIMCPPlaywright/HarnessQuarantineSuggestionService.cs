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
    /// spec: harness-business-content-persist-to-db Task 7
    ///
    /// HarnessQuarantineSuggestionService — DB persistence layer for
    /// HarnessQuarantineSuggestionEntity. The Python quarantine_manager.py
    /// writes the audit-state truth (status / validated_count / reviewer /
    /// promoted_time) via MERGE upsert at each state transition. This
    /// service is the C# read-side counterpart used by HarnessBLL to:
    ///   - List all suggestions for a project (frontend QuarantineReviewPage)
    ///   - Update status on Approve/Reject (dual-write: DB + local JSON)
    ///   - Increment validated_count after a successful pipeline run
    ///   - Mark promoted after git apply + commit succeeds
    ///
    /// Cross-machine visibility: the local _quarantine/*.json files are no
    /// longer the primary source for audit state — DB is. Local files remain
    /// as the diff input (for `git apply`); DB is the truth for reviewer /
    /// validated_count / status so audit work is not lost across machines.
    /// </summary>
    public class HarnessQuarantineSuggestionService : RepositoryFactory
    {
        /// <summary>
        /// Get a suggestion by its SuggestionId. Returns null if not found.
        /// Used by HarnessBLL.ApproveSuggestion / RejectSuggestion to verify
        /// the suggestion exists in DB before updating.
        /// </summary>
        public virtual async Task<HarnessQuarantineSuggestionEntity> GetBySuggestionIdAsync(
            string suggestionId)
        {
            if (string.IsNullOrEmpty(suggestionId)) return null;
            var list = await this.BaseRepository()
                .FindList<HarnessQuarantineSuggestionEntity>(x =>
                    x.SuggestionId == suggestionId
                    && x.BaseIsDelete == 0);
            return list.FirstOrDefault();
        }

        /// <summary>
        /// List all suggestions for a project (any status), ordered by
        /// CreatedTime DESC. Drives the frontend QuarantineReviewPage list.
        /// Returns an empty list when projectId is invalid or no rows exist.
        /// </summary>
        public virtual async Task<List<HarnessQuarantineSuggestionEntity>> ListByProjectAsync(
            long projectId)
        {
            if (projectId <= 0) return new List<HarnessQuarantineSuggestionEntity>();
            var list = await this.BaseRepository()
                .FindList<HarnessQuarantineSuggestionEntity>(x =>
                    x.ProjectId == projectId
                    && x.BaseIsDelete == 0);
            return list
                .OrderByDescending(x => x.CreatedTime)
                .ToList();
        }

        /// <summary>
        /// List suggestions filtered by status for a project.
        /// Used by QuarantineReviewPage to filter "pending only" / "approved only".
        /// </summary>
        public virtual async Task<List<HarnessQuarantineSuggestionEntity>> ListByStatusAsync(
            long projectId, string status)
        {
            if (projectId <= 0 || string.IsNullOrEmpty(status))
                return new List<HarnessQuarantineSuggestionEntity>();
            var list = await this.BaseRepository()
                .FindList<HarnessQuarantineSuggestionEntity>(x =>
                    x.ProjectId == projectId
                    && x.Status == status
                    && x.BaseIsDelete == 0);
            return list
                .OrderByDescending(x => x.CreatedTime)
                .ToList();
        }

        /// <summary>
        /// List approved suggestions with validated_count below the promote
        /// threshold (3). These are the ones awaiting more successful runs.
        /// </summary>
        public virtual async Task<List<HarnessQuarantineSuggestionEntity>> ListApprovedAwaitingValidationAsync(
            long projectId)
        {
            if (projectId <= 0) return new List<HarnessQuarantineSuggestionEntity>();
            var list = await this.BaseRepository()
                .FindList<HarnessQuarantineSuggestionEntity>(x =>
                    x.ProjectId == projectId
                    && x.Status == "approved"
                    && x.ValidatedCount < 3
                    && x.BaseIsDelete == 0);
            return list
                .OrderByDescending(x => x.CreatedTime)
                .ToList();
        }

        /// <summary>
        /// List promote-ready suggestions (status=approved AND validated_count >= 3).
        /// Called by HarnessBLL.PromoteReadyQuarantineSuggestions at StartPipeline entry.
        /// </summary>
        public virtual async Task<List<HarnessQuarantineSuggestionEntity>> ListPromoteReadyAsync(
            long projectId)
        {
            if (projectId <= 0) return new List<HarnessQuarantineSuggestionEntity>();
            var list = await this.BaseRepository()
                .FindList<HarnessQuarantineSuggestionEntity>(x =>
                    x.ProjectId == projectId
                    && x.Status == "approved"
                    && x.ValidatedCount >= 3
                    && x.BaseIsDelete == 0);
            return list
                .OrderByDescending(x => x.CreatedTime)
                .ToList();
        }

        /// <summary>
        /// Update a suggestion's status in DB. Called by HarnessBLL.ApproveSuggestion
        /// and RejectSuggestion AFTER the Python CLI updates the local JSON file
        /// (dual-write pattern — DB is truth, local file is diff input).
        ///
        /// On rejection, validated_count is reset to 0 so the suggestion cannot
        /// accidentally promote later (matches the Python-side behavior in
        /// quarantine_manager.update_suggestion_status).
        /// </summary>
        public virtual async Task<bool> UpdateStatusAsync(
            string suggestionId,
            string newStatus,
            string reviewer,
            string comment,
            bool resetValidatedCount = false)
        {
            var entity = await GetBySuggestionIdAsync(suggestionId);
            if (entity == null) return false;
            entity.Status = newStatus;
            entity.Reviewer = reviewer ?? "";
            entity.Comment = comment ?? "";
            if (resetValidatedCount)
            {
                entity.ValidatedCount = 0;
            }
            await entity.Modify();
            await this.BaseRepository().Update<HarnessQuarantineSuggestionEntity>(entity);
            return true;
        }

        /// <summary>
        /// Atomically increment validated_count for a suggestion in DB.
        /// Called by HarnessBLL.IncrementQuarantineValidatedCount after a
        /// successful pipeline run (exit code 0).
        ///
        /// Returns the new validated_count, or -1 if the suggestion was not
        /// found / not in approved status / already at threshold (matches
        /// the Python-side guard in quarantine_manager.increment_validated_count).
        /// </summary>
        public virtual async Task<int> IncrementValidatedCountAsync(string suggestionId)
        {
            var entity = await GetBySuggestionIdAsync(suggestionId);
            if (entity == null) return -1;
            if (entity.Status != "approved") return -1;
            if (entity.ValidatedCount >= 3) return entity.ValidatedCount;
            entity.ValidatedCount = entity.ValidatedCount + 1;
            await entity.Modify();
            await this.BaseRepository().Update<HarnessQuarantineSuggestionEntity>(entity);
            return entity.ValidatedCount;
        }

        /// <summary>
        /// Mark a suggestion as promoted in DB. Called by
        /// HarnessBLL.PromoteReadyQuarantineSuggestions AFTER git apply +
        /// git commit succeed (the local file is already moved to _promoted/
        /// by the Python CLI; this updates the DB audit-state truth).
        /// </summary>
        public virtual async Task<bool> MarkPromotedAsync(
            string suggestionId, string gitCommitSha)
        {
            var entity = await GetBySuggestionIdAsync(suggestionId);
            if (entity == null) return false;
            entity.Status = "promoted";
            entity.PromotedTime = DateTime.UtcNow;
            entity.Comment = string.IsNullOrEmpty(gitCommitSha)
                ? "Promoted"
                : $"Promoted via git commit {gitCommitSha}";
            await entity.Modify();
            await this.BaseRepository().Update<HarnessQuarantineSuggestionEntity>(entity);
            return true;
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db EF-migration
        ///
        /// Upsert a suggestion by SuggestionId (EF Core). Replaces the
        /// Python-side direct SQL MERGE in quarantine_manager.
        /// _upsert_suggestion_to_db — Python now calls POST /api/Harness/
        /// SaveQuarantineSuggestion which delegates to this method.
        /// </summary>
        public virtual async Task<bool> UpsertBySuggestionIdAsync(
            HarnessQuarantineSuggestionEntity entity)
        {
            if (entity == null || string.IsNullOrEmpty(entity.SuggestionId))
                return false;

            var existing = await GetBySuggestionIdAsync(entity.SuggestionId);
            if (existing != null)
            {
                existing.ProjectId = entity.ProjectId;
                existing.SourceCaseId = entity.SourceCaseId;
                existing.CanonicalFile = entity.CanonicalFile;
                existing.ProposedDiff = entity.ProposedDiff;
                existing.ProposedContent = entity.ProposedContent;
                existing.Confidence = entity.Confidence;
                existing.LlmSuggestionText = entity.LlmSuggestionText;
                existing.Status = entity.Status;
                existing.Reviewer = entity.Reviewer ?? "";
                existing.Comment = entity.Comment ?? "";
                existing.ValidatedCount = entity.ValidatedCount;
                await existing.Modify();
                await this.BaseRepository().Update<HarnessQuarantineSuggestionEntity>(existing);
                return true;
            }
            await entity.Create();
            await this.BaseRepository().Insert<HarnessQuarantineSuggestionEntity>(entity);
            return true;
        }
    }
}
