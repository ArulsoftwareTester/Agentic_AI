using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.MCPTool;
using YiSha.Model.Result.AIMCPPlaywright.TestGroup;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Business.AutoJob.AIMCPPlaywright;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// MCPTool控制器
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class MCPToolController : ControllerBase
    {
        private MCPToolBLL mCPToolBLL = new MCPToolBLL();
        private MCPServerBLL mCPServerBLL = new MCPServerBLL();
        private MCPToolTestCaseStepRelationshipBLL mCPToolTestCaseStepRelationshipBLL = new MCPToolTestCaseStepRelationshipBLL();
        private TestCaseRunResultBLL testCaseRunResultBLL = new TestCaseRunResultBLL();
        private MCPToolScreenshotBLL mCPToolScreenshotBLL = new MCPToolScreenshotBLL();

        /// <summary>
        /// 查询 MCP Tool 并统计被引用的 case 数量
        /// </summary>
        /// <param name="projectId">项目ID</param>
        /// <param name="allmcptool">是否查询所有 MCP Tool (1=是, 0=否)</param>
        /// <param name="testcaseid">测试用例ID（当 allmcptool=0 时使用）</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<MCPToolWithCaseCountModel>>> GetMCPToolListWithCaseCount(string projectId, int allmcptool = 1, string testcaseid = null)
        {
            try
            {
                // 参数验证
                if (string.IsNullOrEmpty(projectId))
                {
                    return new TData<List<MCPToolWithCaseCountModel>>
                    {
                        Tag = 0,
                        Message = "项目ID不能为空",
                        Data = new List<MCPToolWithCaseCountModel>()
                    };
                }

                long projectIdLong;
                if (!long.TryParse(projectId, out projectIdLong))
                {
                    return new TData<List<MCPToolWithCaseCountModel>>
                    {
                        Tag = 0,
                        Message = "项目ID格式错误",
                        Data = new List<MCPToolWithCaseCountModel>()
                    };
                }

                // 1. 根据 projectId 到 MCPServer 表中获取对应的数据
                var mcpserverParam = new MCPServerListParam
                {
                    ProjectId = projectIdLong
                };
                var mcpserverResult = await mCPServerBLL.GetList(mcpserverParam);

                if (mcpserverResult.Data == null || !mcpserverResult.Data.Any())
                {
                    return new TData<List<MCPToolWithCaseCountModel>>
                    {
                        Tag = 1,
                        Message = "未找到对应项目的 MCP Server",
                        Data = new List<MCPToolWithCaseCountModel>()
                    };
                }

                // 2. 收集所有 MCP Server ID
                var mcpserverIds = mcpserverResult.Data
                    .Select(x => x.Id)
                    .Where(id => id.HasValue)
                    .Select(id => id.Value)
                    .ToList();

                if (!mcpserverIds.Any())
                {
                    return new TData<List<MCPToolWithCaseCountModel>>
                    {
                        Tag = 1,
                        Message = "未找到有效的 MCP Server ID",
                        Data = new List<MCPToolWithCaseCountModel>()
                    };
                }

                // 3. 根据 allmcptool 参数查询 MCP Tool 数据
                var mcpToolList = new List<YiSha.Entity.AIMCPPlaywright.MCPToolEntity>();
                
                if (allmcptool == 1)
                {
                    // 查询所有 MCP Tool
                    foreach (var serverId in mcpserverIds)
                    {
                        var mcpToolParam = new MCPToolListParam
                        {
                            MCPServerId = serverId
                        };
                        var mcpToolResult = await mCPToolBLL.GetList(mcpToolParam);
                        if (mcpToolResult.Data != null && mcpToolResult.Data.Any())
                        {
                            mcpToolList.AddRange(mcpToolResult.Data);
                        }
                    }
                }
                else if (allmcptool == 0)
                {
                    // 根据 testcaseid 查询对应的 MCP Tool
                    if (string.IsNullOrEmpty(testcaseid))
                    {
                        return new TData<List<MCPToolWithCaseCountModel>>
                        {
                            Tag = 0,
                            Message = "当 allmcptool=0 时，testcaseid 不能为空",
                            Data = new List<MCPToolWithCaseCountModel>()
                        };
                    }

                    long testcaseIdLong;
                    if (!long.TryParse(testcaseid, out testcaseIdLong))
                    {
                        return new TData<List<MCPToolWithCaseCountModel>>
                        {
                            Tag = 0,
                            Message = "testcaseid 格式错误",
                            Data = new List<MCPToolWithCaseCountModel>()
                        };
                    }

                    // 根据 testcaseId 查询 MCPToolTestCaseStepRelationship
                    var relationshipParam = new MCPToolTestCaseStepRelationshipListParam();
                    var relationshipResult = await mCPToolTestCaseStepRelationshipBLL.GetList(relationshipParam);
                    
                    if (relationshipResult.Data != null && relationshipResult.Data.Any())
                    {
                        // 筛选出指定 testcaseId 的关系记录
                        var filteredRelationships = relationshipResult.Data
                            .Where(x => x.TestCaseId == testcaseIdLong)
                            .ToList();

                        if (filteredRelationships.Any())
                        {
                            // 收集相关的 MCPToolId
                            var mcpToolIdsFromRelationship = filteredRelationships
                                .Select(x => x.MCPToolId)
                                .Distinct()
                                .ToList();

                            // 查询对应的 MCP Tool
                            foreach (var mcpToolId in mcpToolIdsFromRelationship)
                            {
                                // 这里简化处理，实际应该根据 MCPToolId 直接查询
                                // 由于 MCPToolListParam 可能不支持按 ID 查询，我们查询所有然后筛选
                                foreach (var serverId in mcpserverIds)
                                {
                                    var mcpToolParam = new MCPToolListParam
                                    {
                                        MCPServerId = serverId
                                    };
                                    var mcpToolResult = await mCPToolBLL.GetList(mcpToolParam);
                                    if (mcpToolResult.Data != null && mcpToolResult.Data.Any())
                                    {
                                        var filteredTools = mcpToolResult.Data
                                            .Where(x => x.Id.HasValue && x.Id.Value == mcpToolId)
                                            .ToList();
                                        mcpToolList.AddRange(filteredTools);
                                    }
                                }
                            }
                        }
                    }
                }

                if (!mcpToolList.Any())
                {
                    return new TData<List<MCPToolWithCaseCountModel>>
                    {
                        Tag = 1,
                        Message = "未找到 MCP Tool",
                        Data = new List<MCPToolWithCaseCountModel>()
                    };
                }

                // 4. 批量查询所有 MCP Tool 的引用关系
                var mcpToolIds = mcpToolList
                    .Select(x => x.Id)
                    .Where(id => id.HasValue)
                    .Select(id => id.Value)
                    .ToList();

                // 4.1 批量查询 MCPToolTestCaseStepRelationship
                var allRelationships = new List<YiSha.Entity.AIMCPPlaywright.MCPToolTestCaseStepRelationshipEntity>();
                foreach (var toolId in mcpToolIds)
                {
                    var relationshipParam = new MCPToolTestCaseStepRelationshipListParam
                    {
                        MCPToolId = toolId
                    };
                    var relationshipResult = await mCPToolTestCaseStepRelationshipBLL.GetList(relationshipParam);
                    if (relationshipResult.Data != null && relationshipResult.Data.Any())
                    {
                        allRelationships.AddRange(relationshipResult.Data);
                    }
                }

                // 4.2 直接从 MCPToolTestCaseStepRelationship 中获取 TestCaseId 并去重
                // 构建 MCPToolId 到 CaseCount 的映射
                var mcpToolIdToCaseCount = new Dictionary<long, int>();
                foreach (var toolId in mcpToolIds)
                {
                    // 获取该工具的所有关系记录
                    var toolRelationships = allRelationships.Where(x => x.MCPToolId == toolId).ToList();
                    // 提取唯一的 TestCaseId
                    var uniqueCaseIds = toolRelationships.Select(x => x.TestCaseId).Distinct().Count();
                    // 设置 case 数量
                    mcpToolIdToCaseCount[toolId] = uniqueCaseIds;
                }

                // 5. 构建返回结果
                var resultList = new List<MCPToolWithCaseCountModel>();
                var mcpserverDict = mcpserverResult.Data.ToDictionary(x => x.Id, x => x.URL);

                foreach (var tool in mcpToolList)
                {
                    if (!tool.Id.HasValue)
                        continue;

                    // 获取被引用的 case 数量
                    int caseCount = 0;
                    if (mcpToolIdToCaseCount.TryGetValue(tool.Id.Value, out caseCount))
                    {
                        caseCount = caseCount;
                    }

                    // 构建返回模型
                    var model = new MCPToolWithCaseCountModel
                    {
                        Id = tool.Id.ToString(),
                        Name = tool.ToolName,
                        Description = tool.Description,
                        MCPServerId = tool.MCPServerId.ToString(),
                        CaseCount = caseCount,
                        MCPServerName = mcpserverDict.ContainsKey(tool.MCPServerId) ? mcpserverDict[tool.MCPServerId] : ""
                    };

                    resultList.Add(model);
                }

                return new TData<List<MCPToolWithCaseCountModel>>
                {
                    Tag = 1,
                    Message = "查询成功",
                    Data = resultList,
                    Total = resultList.Count
                };
            }
            catch (System.Exception ex)
            {
                // 添加日志记录
                return new TData<List<MCPToolWithCaseCountModel>>
                {
                    Tag = 0,
                    Message = "查询失败：" + ex.Message,
                    Data = new List<MCPToolWithCaseCountModel>()
                };
            }
        }

        /// <summary>
        /// 根据 MCPToolId 查询 MCPToolScreenshot 数据（包含 Tool 详情）
        /// </summary>
        /// <param name="mcpToolId">MCP Tool ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<MCPToolScreenshotWithDetailsModel>>> GetMCPToolScreenshotList(string mcpToolId)
        {
            try
            {
                // 参数验证
                if (string.IsNullOrEmpty(mcpToolId))
                {
                    return new TData<List<MCPToolScreenshotWithDetailsModel>>
                    {
                        Tag = 0,
                        Message = "MCP Tool ID不能为空",
                        Data = new List<MCPToolScreenshotWithDetailsModel>()
                    };
                }

                long mcpToolIdLong;
                if (!long.TryParse(mcpToolId, out mcpToolIdLong))
                {
                    return new TData<List<MCPToolScreenshotWithDetailsModel>>
                    {
                        Tag = 0,
                        Message = "MCP Tool ID格式错误",
                        Data = new List<MCPToolScreenshotWithDetailsModel>()
                    };
                }

                // 1. 查询 MCPTool 信息，获取 ToolName 和 Description
                var toolParam = new MCPToolListParam
                {
                    MCPServerId = 0 // 这里不设置 MCPServerId，因为我们直接通过 Id 查询
                };
                var toolResult = await mCPToolBLL.GetList(toolParam);
                var toolEntity = toolResult.Data?.FirstOrDefault(x => x.Id == mcpToolIdLong);

                // 2. 查询 MCPToolScreenshot 数据
                var screenshotParam = new MCPToolScreenshotListParam();
                var screenshotResult = await mCPToolScreenshotBLL.GetList(screenshotParam);

                if (screenshotResult.Data == null || !screenshotResult.Data.Any())
                {
                    return new TData<List<MCPToolScreenshotWithDetailsModel>>
                    {
                        Tag = 1,
                        Message = "未找到 MCP Tool 截图数据",
                        Data = new List<MCPToolScreenshotWithDetailsModel>()
                    };
                }

                // 3. 过滤出指定 MCPToolId 的数据，并添加 Tool 详情
                var resultData = screenshotResult.Data
                    .Where(x => x.MCPToolId == mcpToolIdLong)
                    .Select(x => new MCPToolScreenshotWithDetailsModel
                    {
                        Id = x.Id?.ToString(),
                        MCPToolId = x.MCPToolId.ToString(),
                        Screenshoot = x.Screenshoot,
                        Comments = x.Comments,
                        ToolName = toolEntity?.ToolName,
                        Description = toolEntity?.Description
                    })
                    .ToList();

                if (!resultData.Any())
                {
                    return new TData<List<MCPToolScreenshotWithDetailsModel>>
                    {
                        Tag = 1,
                        Message = "未找到指定 MCP Tool 的截图数据",
                        Data = new List<MCPToolScreenshotWithDetailsModel>()
                    };
                }

                return new TData<List<MCPToolScreenshotWithDetailsModel>>
                {
                    Tag = 1,
                    Message = "查询成功",
                    Data = resultData,
                    Total = resultData.Count
                };
            }
            catch (System.Exception ex)
            {
                return new TData<List<MCPToolScreenshotWithDetailsModel>>
                {
                    Tag = 0,
                    Message = "查询失败：" + ex.Message,
                    Data = new List<MCPToolScreenshotWithDetailsModel>()
                };
            }
        }

        #region MCPToolScreenshot 增删改

        /// <summary>
        /// 添加 MCP Tool 截图
        /// </summary>
        /// <param name="entity">MCP Tool 截图实体</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> AddMCPToolScreenshot(MCPToolScreenshotEntity entity)
        {
            try
            {
                // 参数验证
                if (entity.MCPToolId <= 0)
                {
                    return new TData<string> { Tag = 0, Message = "MCP Tool ID 不能为空" };
                }

                if (string.IsNullOrEmpty(entity.Screenshoot))
                {
                    return new TData<string> { Tag = 0, Message = "截图不能为空" };
                }

                var result = await mCPToolScreenshotBLL.SaveForm(entity);
                return result;
            }
            catch (System.Exception ex)
            {
                return new TData<string> { Tag = 0, Message = "添加失败：" + ex.Message };
            }
        }

        /// <summary>
        /// 更新 MCP Tool 截图
        /// </summary>
        /// <param name="entity">MCP Tool 截图实体</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> UpdateMCPToolScreenshot(MCPToolScreenshotEntity entity)
        {
            try
            {
                // 参数验证
                if (!entity.Id.HasValue || entity.Id.Value <= 0)
                {
                    return new TData<string> { Tag = 0, Message = "ID 不能为空" };
                }

                if (entity.MCPToolId <= 0)
                {
                    return new TData<string> { Tag = 0, Message = "MCP Tool ID 不能为空" };
                }

                if (string.IsNullOrEmpty(entity.Screenshoot))
                {
                    return new TData<string> { Tag = 0, Message = "截图不能为空" };
                }

                var result = await mCPToolScreenshotBLL.SaveForm(entity);
                return result;
            }
            catch (System.Exception ex)
            {
                return new TData<string> { Tag = 0, Message = "更新失败：" + ex.Message };
            }
        }

        /// <summary>
        /// 删除 MCP Tool 截图
        /// </summary>
        /// <param name="ids">ID 字符串，多个用逗号分隔</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteMCPToolScreenshot(string ids)
        {
            try
            {
                // 参数验证
                if (string.IsNullOrEmpty(ids))
                {
                    return new TData { Tag = 0, Message = "ID 不能为空" };
                }

                var result = await mCPToolScreenshotBLL.DeleteForm(ids);
                return result;
            }
            catch (System.Exception ex)
            {
                return new TData { Tag = 0, Message = "删除失败：" + ex.Message };
            }
        }

        /// <summary>
        /// 查询引用了指定 MCP Tool 的 case 数据
        /// </summary>
        /// <param name="mcpToolId">MCP Tool ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TestGroupTestCaseResult> GetCasesByMCPToolId(string mcpToolId)
        {
            try
            {
                // 参数验证
                if (string.IsNullOrEmpty(mcpToolId))
                {
                    return new TestGroupTestCaseResult
                    {
                        Tag = 0,
                        Message = "MCP Tool ID不能为空"
                    };
                }

                long mcpToolIdLong;
                if (!long.TryParse(mcpToolId, out mcpToolIdLong))
                {
                    return new TestGroupTestCaseResult
                    {
                        Tag = 0,
                        Message = "MCP Tool ID格式错误"
                    };
                }

                // 1. 根据 MCPToolId 到 MCPToolTestCaseStepRelationship 表中查询 TestCaseId
                var relationshipParam = new MCPToolTestCaseStepRelationshipListParam
                {
                    MCPToolId = mcpToolIdLong
                };
                var relationshipResult = await mCPToolTestCaseStepRelationshipBLL.GetList(relationshipParam);

                if (relationshipResult.Data == null || !relationshipResult.Data.Any())
                {
                    return new TestGroupTestCaseResult
                    {
                        Tag = 1,
                        Message = "未找到引用该 MCP Tool 的 case",
                        Data = new List<YiSha.Model.APIInput.TestCase.TestCaseModel>()
                    };
                }

                // 2. 直接从 MCPToolTestCaseStepRelationship 中获取 TestCaseId 并去重
                var caseIds = relationshipResult.Data
                    .Select(x => x.TestCaseId)
                    .Distinct()
                    .ToHashSet();

                if (!caseIds.Any())
                {
                    return new TestGroupTestCaseResult
                    {
                        Tag = 1,
                        Message = "未找到引用该 MCP Tool 的 case",
                        Data = new List<YiSha.Model.APIInput.TestCase.TestCaseModel>()
                    };
                }

                // 3. 构建查询参数，调用 GetSuiteTestCasePageList
                var testCaseParam = new TestCaseListParam
                {
                    TestCaseIds = caseIds.Select(x => x.ToString()).ToList()
                };

                TestCaseBLL testCaseBLL = new TestCaseBLL();
                var result = await testCaseBLL.GetSuiteTestCasePageList(testCaseParam, new Pagination { PageSize = 1000 }); // 设置足够大的分页大小

                // 4. 构建返回结果
                var testGroupTestCaseResult = new TestGroupTestCaseResult
                {
                    Tag = result.Tag,
                    Message = result.Message,
                    Data = result.Data,
                    Total = result.Total
                };

                if (result.Data != null && result.Data.Any())
                {
                    testGroupTestCaseResult.SuccessCount = result.Data.Count(t => t.RunResult == TestCaseRunResult.Success);
                    testGroupTestCaseResult.FailureCount = result.Data.Count(t => t.RunResult == TestCaseRunResult.Failure);
                    testGroupTestCaseResult.NotRunCount = result.Data.Count(t => t.RunResult == TestCaseRunResult.NotRun);
                }

                return testGroupTestCaseResult;
            }
            catch (System.Exception ex)
            {
                return new TestGroupTestCaseResult
                {
                    Tag = 0,
                    Message = "查询失败：" + ex.Message
                };
            }
        }

        /// <summary>
        /// 上传 MCP Tool 图片
        /// </summary>
        /// <param name="file">图片文件</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> UploadMCPToolImage(IFormFile file)
        {
            try
            {
                // 调用系统中的 UploadFile 方法
                TData<string> obj = await FileHelper.UploadFile(19, file);
                return obj;
            }
            catch (System.Exception ex)
            {
                return new TData<string> { Tag = 0, Message = "上传失败：" + ex.Message };
            }
        }

        /// <summary>
        /// 执行 MCP Tools 更新任务
        /// </summary>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> RunMCPToolsUpdateJob()
        {
            try
            {
                await new MCPToolsUpdateJob().Run();
                return new TData<string> { Tag = 1, Message = "MCP Tools 更新任务执行成功" };
            }
            catch (System.Exception ex)
            {
                return new TData<string> { Tag = 0, Message = "MCP Tools 更新任务执行失败：" + ex.Message };
            }
        }

        [HttpGet]
        public async Task<TData<List<AffectedTestCaseInfo>>> GetAffectedSteps(string mcpToolId)
        {
            long toolId = mcpToolId.ParseToLong();
            if (toolId <= 0)
            {
                return new TData<List<AffectedTestCaseInfo>> { Tag = 0, Message = "mcpToolId 参数无效" };
            }
            return await mCPToolBLL.GetAffectedStepsAsync(toolId);
        }

        [HttpPost]
        public async Task<TData<SelectiveUnlockResult>> SelectiveUnlockAffectedSteps(SelectiveUnlockAffectedStepsInput input)
        {
            if (input == null || input.McpToolId <= 0)
            {
                return new TData<SelectiveUnlockResult> { Tag = 0, Message = "mcpToolId 参数无效" };
            }
            return await mCPToolBLL.SelectiveUnlockAffectedStepsAsync(input.McpToolId);
        }

        #endregion
    }

    public class SelectiveUnlockAffectedStepsInput
    {
        public long McpToolId { get; set; }
    }
}
