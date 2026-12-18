using System;
using System.Linq;
using System.Text;
using System.Data.Common;
using System.Linq.Expressions;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Data;
using YiSha.Data.Repository;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-12 10:24
    /// 描 述：服务类
    /// </summary>
    public class ProjectService :  RepositoryFactory
    {
        #region 获取数据
        public async Task<List<ProjectEntity>> GetList(ProjectListParam param)
        {
            var expression = ListFilter(param);
            var list = await this.BaseRepository().FindList(expression);
            return list.ToList();
        }

        public async Task<List<ProjectEntity>> GetPageList(ProjectListParam param, Pagination pagination)
        {
            var expression = ListFilter(param);
            var list= await this.BaseRepository().FindList(expression, pagination);
            return list.ToList();
        }

        public async Task<ProjectEntity> GetEntity(long id)
        {
            return await this.BaseRepository().FindEntity<ProjectEntity>(id);
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db Task 9
        ///
        /// Get a project's semantic snapshot JSON by slug (normalized project name).
        /// Used by the MCP executor's config_loader (via ProjectController.
        /// GetSemanticSnapshot API) to read the snapshot from DB FIRST, then
        /// fall back to local {project}.gen.yaml only on DB miss.
        ///
        /// Slug normalization: lowercase + spaces→underscores (matches
        /// HarnessRunBLL.NormalizeProjectName). For example:
        ///   "Testing Coworker" → "testing_coworker"
        ///   "OneForma"         → "oneforma"
        ///
        /// Returns null when:
        ///   - slug is null/empty
        ///   - no ProjectEntity matches the normalized slug
        ///   - matching ProjectEntity has SemanticSnapshotJson = null
        ///     (project created before this feature shipped, or harness
        ///     pipeline has not yet been run on this project)
        /// </summary>
        /// <remarks>
        /// spec: harness-business-content-persist-to-db Task 12
        /// Marked virtual so Moq can mock this method in ProjectBLL unit tests
        /// (avoids needing a real DB connection for the test).
        /// </remarks>
        public virtual async Task<ProjectEntity> GetBySlugAsync(string slug)
        {
            if (string.IsNullOrEmpty(slug)) return null;
            var list = await this.BaseRepository()
                .FindList<ProjectEntity>(x => x.BaseIsDelete == 0);
            foreach (var entity in list)
            {
                var normalized = NormalizeProjectName(entity.Name ?? "");
                if (string.Equals(normalized, slug, StringComparison.OrdinalIgnoreCase))
                {
                    return entity;
                }
            }
            return null;
        }
        #endregion

        #region 提交数据
        public async Task SaveForm(ProjectEntity entity)
        {
            if (entity.Id.IsNullOrZero())
            {
                await entity.Create();
                await this.BaseRepository().Insert(entity);
            }
            else
            {
                await entity.Modify();
                await this.BaseRepository().Update(entity);
            }
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db EF-migration
        ///
        /// Save the semantic snapshot JSON to ProjectEntity (EF Core Update).
        /// Replaces the Python-side direct SQL UPDATE in db_persistence.py —
        /// Python now calls POST /Project/SaveSemanticSnapshot which delegates
        /// to this method. All DB writes go through EF Core (no raw SQL).
        ///
        /// Behavior:
        ///   - Loads the ProjectEntity by Id
        ///   - Sets SemanticSnapshotJson, increments SemanticSnapshotVersion,
        ///     sets SemanticSnapshotUpdatedTime + BaseModifyTime
        ///   - Saves via EF Core Update
        ///   - Returns true on success, false if project not found
        /// </summary>
        public virtual async Task<bool> SaveSemanticSnapshotAsync(
            long projectId,
            string snapshotJson,
            string frameworkLabel = "")
        {
            if (projectId <= 0 || string.IsNullOrEmpty(snapshotJson))
                return false;

            var entity = await this.BaseRepository()
                .FindEntity<ProjectEntity>(projectId);
            if (entity == null || entity.BaseIsDelete == 1)
                return false;

            entity.SemanticSnapshotJson = snapshotJson;
            entity.SemanticSnapshotVersion = entity.SemanticSnapshotVersion + 1;
            entity.SemanticSnapshotUpdatedTime = DateTime.Now;
            await entity.Modify();
            await this.BaseRepository().Update<ProjectEntity>(entity);
            return true;
        }

        public async Task DeleteForm(string ids)
        {
            long[] idArr = TextHelper.SplitToArray<long>(ids, ',');
            await this.BaseRepository().Delete<ProjectEntity>(idArr);
        }
        #endregion

        #region 私有方法
        private Expression<Func<ProjectEntity, bool>> ListFilter(ProjectListParam param)
        {
            var expression = LinqExtensions.True<ProjectEntity>();
            if (param != null)
            {
            }
            return expression;
        }

        /// <summary>
        /// Project name normalization — the CANONICAL simple-rule implementation
        /// (lowercase + spaces→underscores). Used by GetBySlugAsync to match the
        /// slug passed by the frontend/MCP-executor against ProjectEntity.Name
        /// (display name). For example: "Testing Coworker" → "testing_coworker".
        ///
        /// P-Fix-CopyDrift: this is the single source of truth for the file-path
        /// slug rule. Former private copies in HarnessBLL / HarnessRunBLL /
        /// OntologyBLL / DashboardBLL / CapabilityGapBLL.NormalizeProjectKey /
        /// PrecheckRerunBLL / CqInventoryController.NormalizeSlug now delegate
        /// here. Note: CapabilityGapBLL.NormalizeProjectName is a DIFFERENT
        /// (hybrid known-key) rule for semantic-snapshot project keys — do not
        /// merge the two.
        ///
        /// spec: harness-business-content-persist-to-db Task 12
        /// Made public static to allow direct unit testing of the normalization
        /// logic without DB access.
        /// </summary>
        public static string NormalizeProjectName(string name)
            => name?.Trim().ToLowerInvariant().Replace(' ', '_') ?? string.Empty;
        #endregion
    }
}
