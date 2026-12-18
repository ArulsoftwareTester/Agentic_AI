using System;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-12 10:24
    /// 描 述：业务类
    /// </summary>
    public class ProjectBLL
    {
        private ProjectService projectService = new ProjectService();

        /// <summary>
        /// spec: harness-business-content-persist-to-db Task 12
        /// Default constructor — uses a real ProjectService instance.
        /// </summary>
        public ProjectBLL() { }

        /// <summary>
        /// spec: harness-business-content-persist-to-db Task 12
        /// Internal constructor for unit testing — allows injecting a mocked
        /// ProjectService (via Moq) so GetSemanticSnapshotBySlug can be tested
        /// without DB access. Mirrors HarnessBLL's internal constructor pattern.
        /// </summary>
        internal ProjectBLL(ProjectService service)
        {
            projectService = service ?? new ProjectService();
        }

        #region 获取数据
        public async Task<TData<List<ProjectEntity>>> GetList(ProjectListParam param)
        {
            TData<List<ProjectEntity>> obj = new TData<List<ProjectEntity>>();
            obj.Data = await projectService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<ProjectEntity>>> GetPageList(ProjectListParam param, Pagination pagination)
        {
            TData<List<ProjectEntity>> obj = new TData<List<ProjectEntity>>();
            obj.Data = await projectService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<ProjectEntity>> GetEntity(long id)
        {
            TData<ProjectEntity> obj = new TData<ProjectEntity>();
            obj.Data = await projectService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }

        /// <summary>
        /// Task 12.9 — Look up a project by its slug (normalized project name).
        ///
        /// Unlike GetSemanticSnapshotBySlug, this returns the ProjectEntity
        /// regardless of whether SemanticSnapshotJson is populated. Used by
        /// TermKnowledgeController.GetKnowledgeByProjectName to resolve the
        /// projectId needed by the knowledge base providers.
        ///
        /// Slug normalization (handled by ProjectService.GetBySlugAsync):
        ///   entity.Name "Testing Coworker" → normalized "testing_coworker"
        ///   compared case-insensitively against the input slug.
        /// </summary>
        /// <param name="slug">Normalized project name (e.g., "oneforma", "testing_coworker")</param>
        /// <returns>Tag=1 + Data=ProjectEntity when found; Tag=0 when no match.</returns>
        public async Task<TData<ProjectEntity>> GetBySlug(string slug)
        {
            TData<ProjectEntity> obj = new TData<ProjectEntity>();
            try
            {
                var entity = await projectService.GetBySlugAsync(slug);
                if (entity != null)
                {
                    obj.Data = entity;
                    obj.Tag = 1;
                }
                else
                {
                    obj.Message = $"No project found for slug='{slug}'";
                }
            }
            catch (Exception ex)
            {
                obj.Message = $"GetBySlug failed: {ex.Message}";
                LogHelper.Warn(
                    $"[ProjectBLL.GetBySlug] FAILED for slug='{slug}' "
                    + $"(non-blocking): {ex.Message}");
            }
            return obj;
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db Task 9
        ///
        /// Get a project's semantic snapshot JSON by slug (normalized project name).
        /// Used by the MCP executor's config_loader (via ProjectController.
        /// GetSemanticSnapshot API) to read the snapshot from DB FIRST, then
        /// fall back to local {project}.gen.yaml only on DB miss.
        ///
        /// Returns the full ProjectEntity (caller reads SemanticSnapshotJson,
        /// SemanticSnapshotVersion, SemanticSnapshotUpdatedTime fields). Tag=0
        /// when no match or SemanticSnapshotJson is null (caller falls back).
        /// </summary>
        public async Task<TData<ProjectEntity>> GetSemanticSnapshotBySlug(string slug)
        {
            TData<ProjectEntity> obj = new TData<ProjectEntity>();
            try
            {
                var entity = await projectService.GetBySlugAsync(slug);
                if (entity != null && !string.IsNullOrEmpty(entity.SemanticSnapshotJson))
                {
                    obj.Data = entity;
                    obj.Tag = 1;
                }
                else
                {
                    // DB miss — caller (MCP executor) falls back to local yaml
                    obj.Message = $"No SemanticSnapshotJson for slug='{slug}' (project not found or snapshot not yet generated by harness pipeline)";
                }
            }
            catch (Exception ex)
            {
                obj.Message = $"GetSemanticSnapshotBySlug failed: {ex.Message}";
                LogHelper.Warn(
                    $"[ProjectBLL.GetSemanticSnapshotBySlug] FAILED for slug='{slug}' "
                    + $"(non-blocking): {ex.Message}");
            }
            return obj;
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db EF-migration
        ///
        /// Save the semantic snapshot JSON to ProjectEntity (EF Core Update).
        /// Delegates to ProjectService.SaveSemanticSnapshotAsync. Replaces
        /// Python-side direct SQL UPDATE.
        /// </summary>
        public async Task<TData<bool>> SaveSemanticSnapshotAsync(
            long projectId, string snapshotJson, string frameworkLabel)
        {
            TData<bool> obj = new TData<bool>();
            try
            {
                var ok = await projectService.SaveSemanticSnapshotAsync(
                    projectId, snapshotJson, frameworkLabel);
                obj.Data = ok;
                obj.Tag = ok ? 1 : 0;
                if (!ok)
                {
                    obj.Message = $"SaveSemanticSnapshotAsync returned false — projectId={projectId} not found or snapshotJson empty";
                }
            }
            catch (Exception ex)
            {
                obj.Message = $"SaveSemanticSnapshotAsync failed: {ex.Message}";
                obj.Tag = 0;
                LogHelper.Warn(
                    $"[ProjectBLL.SaveSemanticSnapshotAsync] FAILED for projectId={projectId} "
                    + $"(non-blocking): {ex.Message}");
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(ProjectEntity entity)
        {
            TData<string> obj = new TData<string>();
            await projectService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await projectService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法
        #endregion
    }
}
