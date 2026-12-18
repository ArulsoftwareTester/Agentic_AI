using Microsoft.AspNetCore.Mvc;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.Project;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class ProjectController : ControllerBase
    {
        ProjectBLL projectBLL = new ProjectBLL();

        /// <summary>
        /// 获取project
        /// </summary>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<ProjectEntity>>> Get()
        {
            var result = await projectBLL.GetList(new ProjectListParam());
            return result;
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db Task 9
        ///
        /// Get a project's semantic snapshot JSON by slug (normalized project name).
        /// Used by the MCP executor's config_loader to read the snapshot from DB
        /// FIRST, then fall back to local {project}.gen.yaml only on DB miss.
        ///
        /// Route: GET /Project/GetSemanticSnapshot?slug={slug}
        /// Returns:
        ///   - Tag=1 + Data = ProjectEntity (with SemanticSnapshotJson +
        ///     SemanticSnapshotVersion + SemanticSnapshotUpdatedTime fields)
        ///     when DB has a snapshot for this slug.
        ///   - Tag=0 when DB miss (no ProjectEntity matches the slug, or
        ///     SemanticSnapshotJson is null — e.g. project created before
        ///     this feature shipped, or harness pipeline has not yet been
        ///     run on this project). The MCP executor falls back to local yaml.
        /// </summary>
        [HttpGet]
        public async Task<TData<ProjectEntity>> GetSemanticSnapshot(string slug)
        {
            return await projectBLL.GetSemanticSnapshotBySlug(slug);
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db EF-migration
        ///
        /// Save the semantic snapshot JSON to ProjectEntity (EF Core Update).
        /// Replaces the Python-side direct SQL UPDATE in db_persistence.py.
        /// Python now calls this endpoint instead of connecting to DB directly.
        ///
        /// Route: POST /Project/SaveSemanticSnapshot
        /// Body: { "projectId": 123, "snapshotJson": "...", "frameworkLabel": "antd-test" }
        /// Returns: Tag=1 on success, Tag=0 on failure (project not found, etc.)
        /// </summary>
        [HttpPost]
        public async Task<TData<bool>> SaveSemanticSnapshot(
            [Microsoft.AspNetCore.Mvc.FromBody] SaveSemanticSnapshotInput input)
        {
            return await projectBLL.SaveSemanticSnapshotAsync(
                input.ProjectId, input.SnapshotJson, input.FrameworkLabel ?? "");
        }
        /// <summary>
        /// 创建Project
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdate(ProjectCreateOrUpdateInput entity)
        {
            if (!string.IsNullOrEmpty(entity.Id))
            {
                var exist = await projectBLL.GetEntity(entity.Id.ParseToLong());
                if (exist != null && exist.Data != null)
                {
                    exist.Data.Name = entity.Name;
                    exist.Data.Description = entity.Description;
                    exist.Data.IsInUse = entity.IsInUse;
                    // spec: app-ux-journey-design §3.4/P0-2 — App 渠道配置仅在输入非 null 时覆盖，
                    // null 保持原值（不传 = 不修改既有配置）
                    if (entity.AppSettingsJson != null)
                    {
                        exist.Data.AppSettingsJson = entity.AppSettingsJson;
                    }
                    #pragma warning disable CS0618 // MCP 端点字段已废弃，改用 appsettings.json 配置
                    // 不再写入 McpBaseUrl/OneFormaMcpEndpoint/PlaywrightMcpEndpoint
                    // 这些字段统一由 appsettings.json Orchestrator:MCP 节点配置
                    #pragma warning restore CS0618
                    return await projectBLL.SaveForm(exist.Data);
                }
            }
            var result = await projectBLL.SaveForm(new ProjectEntity { Name = entity.Name, Description = entity.Description, IsInUse = entity.IsInUse, AppSettingsJson = entity.AppSettingsJson });
            return result;
        }
        /// <summary>
        /// 删除Project
        /// </summary>
        /// <param name="Id"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> Delete(string Id)
        {
            var result = await projectBLL.DeleteForm(Id);
            return result;
        }
    }
}
