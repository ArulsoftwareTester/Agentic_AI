using System;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util.Extension;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// spec: harness-console-ux-fixes Task 1
    ///
    /// HarnessInputsService — DB persistence layer for HarnessInputsEntity.
    /// Persists Step 2 form inputs (source code path, app URL, login creds,
    /// pipeline mode, advanced-option checkboxes) to DB so the Console page
    /// can load saved inputs on page refresh instead of relying on
    /// localStorage-only persistence. Keyed by ProjectId (unique upsert).
    /// </summary>
    public class HarnessInputsService : RepositoryFactory
    {
        /// <summary>
        /// Get the saved inputs for a project. Returns null when no row
        /// exists in DB for this project (caller treats null as "use defaults").
        /// </summary>
        public virtual async Task<HarnessInputsEntity> GetByProjectIdAsync(long projectId)
        {
            if (projectId <= 0) return null;
            var list = await this.BaseRepository().FindList<HarnessInputsEntity>(
                x => x.ProjectId == projectId && x.BaseIsDelete == 0);
            return list?.FirstOrDefault();
        }

        /// <summary>
        /// Upsert inputs by ProjectId (EF Core). Replaces localStorage-only
        /// persistence so inputs survive page refresh across machines.
        ///
        /// Behavior:
        ///   - If a row with the same ProjectId exists → update fields + Modify()
        ///   - Else → Insert a new row with Create()
        /// </summary>
        public virtual async Task<bool> UpsertByProjectIdAsync(HarnessInputsEntity entity)
        {
            if (entity == null || entity.ProjectId <= 0)
                return false;

            var existing = await GetByProjectIdAsync(entity.ProjectId);
            if (existing != null)
            {
                // Update existing row — preserve Id + BaseCreateTime
                existing.SourceCodePath = entity.SourceCodePath ?? "";
                existing.ApplicationUrl = entity.ApplicationUrl ?? "";
                existing.LoginUsername = entity.LoginUsername ?? "";
                existing.LoginPassword = entity.LoginPassword ?? "";
                existing.Mode = entity.Mode ?? "source-driven";
                existing.SkipRuntimeProbe = entity.SkipRuntimeProbe;
                existing.SkipPrecheck = entity.SkipPrecheck;
                existing.SkipSelfVerify = entity.SkipSelfVerify;
                await existing.Modify();
                await this.BaseRepository().Update<HarnessInputsEntity>(existing);
                return true;
            }
            // Insert new row
            await entity.Create();
            await this.BaseRepository().Insert<HarnessInputsEntity>(entity);
            return true;
        }
    }
}
