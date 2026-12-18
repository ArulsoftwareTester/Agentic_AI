using Microsoft.AspNetCore.Mvc;
using Microsoft.IdentityModel.Tokens;
using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.TermKnowledge;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// Task 12.9 — Project knowledge base endpoints for harness standardize.
    /// Active endpoints: GetKnowledgeByProjectId, GetKnowledgeByProjectName.
    /// Legacy CRUD endpoints below are deprecated (commented out).
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class TermKnowledgeController : ControllerBase
    {
        TermKnowledgeBLL termKnowledgeBLL = new TermKnowledgeBLL();

        /// <summary>
        /// GET /TermKnowledge/GetKnowledgeByProjectId?projectId=...&amp;projectName=...
        /// Task 12.9 — Returns the project knowledge base text for harness standardize.
        /// Uses KnowledgeProviderFactory to route to the correct provider
        /// (OneFormaKnowledgeProvider for oneforma, DatabaseKnowledgeProvider for others).
        /// </summary>
        [HttpGet]
        public async Task<TData<string>> GetKnowledgeByProjectId(long projectId, string projectName = "")
        {
            var obj = new TData<string>();
            try
            {
                if (projectId <= 0)
                {
                    obj.Tag = 0;
                    obj.Message = "projectId must be positive";
                    return obj;
                }

                // Use KnowledgeProviderFactory to get the correct provider
                var provider = YiSha.Business.AIMCPPlaywright.Orchestrator.KnowledgeProviderFactory.GetProvider(projectName);
                var knowledge = await provider.GetKnowledgeAsync(projectId);

                obj.Tag = 1;
                obj.Data = knowledge ?? "";
                obj.Message = string.IsNullOrEmpty(knowledge)
                    ? "No knowledge base records found for project"
                    : $"Loaded knowledge base ({knowledge.Length} chars)";
                return obj;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = $"Failed to load knowledge: {ex.Message}";
                return obj;
            }
        }

        /// <summary>
        /// GET /TermKnowledge/GetKnowledgeByProjectName?projectName=...
        /// Task 12.9 — Returns the project knowledge base text by project name.
        ///
        /// Resolves the projectId from ProjectEntity by slug (normalized name),
        /// then delegates to KnowledgeProviderFactory just like the runtime
        /// OrchestratorOpenAiService.StandardizeTestSteps does. This avoids
        /// the Python harness needing to do a two-step API call (name → id → knowledge).
        ///
        /// For "oneforma": uses OneFormaKnowledgeProvider (hardcoded knowledge,
        /// projectId is ignored by the provider but still resolved for consistency).
        /// For other projects: uses DatabaseKnowledgeProvider (queries
        /// TermKnowledgeEntity by projectId).
        /// </summary>
        [HttpGet]
        public async Task<TData<string>> GetKnowledgeByProjectName(string projectName)
        {
            var obj = new TData<string>();
            try
            {
                if (string.IsNullOrWhiteSpace(projectName))
                {
                    obj.Tag = 0;
                    obj.Message = "projectName must not be empty";
                    return obj;
                }

                // Look up the project by slug (normalized name) to get the projectId.
                // ProjectBLL.GetBySlug delegates to ProjectService.GetBySlugAsync which
                // normalizes entity.Name (e.g., "Testing Coworker" → "testing_coworker")
                // and compares case-insensitively against the input slug.
                var projectBll = new ProjectBLL();
                var projectResult = await projectBll.GetBySlug(projectName);
                long projectId = projectResult?.Data?.Id ?? 0;

                // Use KnowledgeProviderFactory to get the correct provider.
                // For "oneforma" → OneFormaKnowledgeProvider (hardcoded, ignores projectId).
                // For others → DatabaseKnowledgeProvider (queries TermKnowledgeEntity by projectId).
                var provider = YiSha.Business.AIMCPPlaywright.Orchestrator.KnowledgeProviderFactory.GetProvider(projectName);
                var knowledge = await provider.GetKnowledgeAsync(projectId);

                obj.Tag = 1;
                obj.Data = knowledge ?? "";
                obj.Message = string.IsNullOrEmpty(knowledge)
                    ? "No knowledge base records found for project"
                    : $"Loaded knowledge base ({knowledge.Length} chars) for projectId={projectId}";
                return obj;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = $"Failed to load knowledge: {ex.Message}";
                return obj;
            }
        }

        //    ///<summary>
        //    /// 获取列表
        //    ///</summary>
        //    [HttpPost]
        //    public async Task<TData<List<TermKnowledgeEntity>>> GetListKnowledge([FromBody] TermKnowledgeListParam param)
        //    {
        //        try
        //        {
        //            // 输入验证
        //            if (param == null)
        //            {
        //                return new TData<List<TermKnowledgeEntity>>
        //                {
        //                    Tag = 0,
        //                    Message = "参数不能为空",
        //                    Data = new List<TermKnowledgeEntity>()
        //                };
        //            }
        //            var pageResult = await termKnowledgeBLL.GetPageList(param, param);
        //            // 转换分页结果为列表
        //            return new TData<List<TermKnowledgeEntity>>
        //            {
        //                Tag = 1,
        //                Message = "查询成功",
        //                Data = pageResult.Data,
        //                Total = pageResult.Data.Count,
        //            };
        //        }
        //        catch (Exception ex)
        //        {
        //            return new TData<List<TermKnowledgeEntity>>
        //            {
        //                Tag = 0,
        //                Message = "获取数据失败，请稍后重试",
        //                Data = new List<TermKnowledgeEntity>()
        //            };
        //        }
        //    }
        //    ///<summary>
        //    /// 根据id获取TermKnowledge详情
        //    ///</summary>
        //    [HttpGet]
        //    public async Task<TData<TermKnowledgeEntity>> GetKnowledge(long id)
        //    {
        //        var result = await termKnowledgeBLL.GetEntity(id);
        //        return result;
        //    }
        //    ///<summary>
        //    /// 删除TermKnowledge
        //    ///</summary>
        //    ///<param name="ids"></param>
        //    [HttpGet]
        //    public async Task<TData> DeleteKnowledge(string ids)
        //    {
        //        var result = await termKnowledgeBLL.DeleteForm(ids);
        //        return result;
        //    }
        //    ///<summary>
        //    /// 新增或修改TermKnowledge
        //    ///</summary>
        //    [HttpPost]
        //    public async Task<TData<string>> CreateOrUpdateKnowledge(TermKnowledgeCreateOrUpdate entity)
        //    {
        //        if (entity == null)
        //        {
        //            return new TData<string>
        //            {
        //                Tag = 0,
        //                Message = "参数不能为空",
        //                Data = ""
        //            };
        //        }
        //        if (!string.IsNullOrEmpty(entity.Id))
        //        {
        //            var exist = await termKnowledgeBLL.GetEntity(entity.Id.ParseToLong());
        //            if (exist.Data != null)
        //            {
        //                exist.Data.SuiteId = entity.SuiteId.ParseToLong();
        //                exist.Data.SuiteName = entity.SuiteName;
        //                exist.Data.TestCaseId = entity.TestCaseId.ParseToLong();
        //                exist.Data.TestCaseName = entity.TestCaseName;
        //                exist.Data.TermKnowledge = entity.TermKnowledge;
        //                return await termKnowledgeBLL.SaveForm(exist.Data);
        //            }
        //            else
        //            {
        //                return new TData<string> { Tag = 0, Message = "Id 无效" };
        //            }
        //        }
        //        var result = await termKnowledgeBLL.SaveForm(new TermKnowledgeEntity
        //        {
        //            ProjectId = entity.ProjectId.ParseToLong(),
        //            SuiteId = entity.SuiteId.ParseToLong(),
        //            SuiteName = entity.SuiteName,
        //            TestCaseId = entity.TestCaseId.ParseToLong(),
        //            TestCaseName = entity.TestCaseName,
        //            TermKnowledge = entity.TermKnowledge
        //        });
        //        return result;
        //    }
        //}
    }
}

