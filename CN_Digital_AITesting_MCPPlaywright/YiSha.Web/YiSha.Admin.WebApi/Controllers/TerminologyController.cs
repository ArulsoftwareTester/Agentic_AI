using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.Terminology;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.Terminology;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 术语库增删改查
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class TerminologyController
    {
        TerminologyBLL terminologyBLL = new TerminologyBLL();
        IntentBLL intentBLL = new IntentBLL();
        IntentMappingBLL intentMappingBLL = new IntentMappingBLL();
        TestCaseService testCaseService = new TestCaseService();
        SuiteService suiteService = new SuiteService();

        /// <summary>
        /// 获取术语列表（包含术语库和意图数据）
        /// </summary>
        /// <param name="param"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<TerminologyMergedModel>>> GetList([FromBody] TerminologyListParam param)
        {
            try
            {
                // 输入验证
                if (param == null)
                {
                    return new TData<List<TerminologyMergedModel>>
                    {
                        Tag = 0,
                        Message = "参数不能为空",
                        Data = new List<TerminologyMergedModel>()
                    };
                }

                var mergedList = new List<TerminologyMergedModel>();

                // 1. 获取术语库数据
                var terminologyPageResult = await terminologyBLL.GetPageList(param, param);
                if (terminologyPageResult.Data != null && terminologyPageResult.Data.Any())
                {
                    foreach (var item in terminologyPageResult.Data)
                    {
                        mergedList.Add(new TerminologyMergedModel
                        {
                            Id = item.Id?.ToString(),
                            ProjectId = item.ProjectId.ToString(),
                            Word = item.Word,
                            Explaination = item.Explaination,
                            FirstChar = item.FirstChar.ToString(),
                            MCPTool = item.MCPTool?.ToString(),
                            IsIntent = false,
                            IntentId = null,
                            TestcaseId = null
                        });
                    }
                }

                // 2. 获取意图数据（IntentEntity 和 IntentMappingEntity）
                var intentListParam = new IntentListParam();
                var intentResult = await intentBLL.GetList(intentListParam);
                if (intentResult.Data != null && intentResult.Data.Any())
                {
                    // 批量获取所有意图的映射关系，避免N+1查询问题
                    var intentIds = intentResult.Data.Where(x => x.Id.HasValue).Select(x => x.Id.Value).ToList();
                    var mappingResult = await intentMappingBLL.GetListByIntentIds(intentIds);
                    
                    // 批量获取所有意图关联的测试用例，用于获取 TestId
                    var testCaseIds = intentResult.Data.Where(x => x.TestcaseId > 0).Select(x => x.TestcaseId).Distinct().ToList();
                    var testCaseIdToTestIdMap = new Dictionary<long, string>();
                    if (testCaseIds.Any())
                    {
                        var testCaseListParam = new TestCaseListParam
                        {
                            TestCaseIds = testCaseIds.Select(id => id.ToString()).ToList()
                        };
                        var testCases = await testCaseService.GetList(testCaseListParam);
                        foreach (var tc in testCases)
                        {
                            if (tc.Id.HasValue)
                            {
                                testCaseIdToTestIdMap[tc.Id.Value] = tc.TestId;
                            }
                        }
                    }

                    // 批量获取所有Suite，构建 testCaseId -> suiteName 映射（边界匹配）
                    var allSuites = await suiteService.GetList(new SuiteListParam());
                    Func<long, string> findSuiteName = (tcId) =>
                    {
                        return allSuites.FirstOrDefault(s =>
                            !string.IsNullOrEmpty(s.TestCaseIds) &&
                            ($",{s.TestCaseIds},".Contains($",{tcId},"))
                        )?.Name;
                    };
                    
                    // 按IntentId分组映射关系，提升查询性能
                    var mappingsByIntentId = new Dictionary<long, List<IntentMappingEntity>>();
                    if (mappingResult.Data != null && mappingResult.Data.Any())
                    {
                        mappingsByIntentId = mappingResult.Data
                            .GroupBy(m => m.IntentId)
                            .ToDictionary(g => g.Key, g => g.ToList());
                    }
                    
                    foreach (var intent in intentResult.Data)
                    {
                        // 从字典中获取该意图关联的测试步骤
                        string mergedTestSteps = null;
                        if (intent.Id.HasValue && mappingsByIntentId.TryGetValue(intent.Id.Value, out var mappings))
                        {
                            var sortedMappings = mappings.OrderBy(m => m.SortOrder);
                            mergedTestSteps = string.Join("\n", sortedMappings.Select(m => m.TestStep).Where(s => !string.IsNullOrEmpty(s)));
                        }

                        // 获取关联测试用例的 TestId（业务标识）
                        string testId = null;
                        if (intent.TestcaseId > 0 && testCaseIdToTestIdMap.TryGetValue(intent.TestcaseId, out var mappedTestId))
                        {
                            testId = mappedTestId;
                        }

                        // 获取关联的套件名称
                        string suiteName = null;
                        if (intent.TestcaseId > 0)
                        {
                            suiteName = findSuiteName(intent.TestcaseId);
                        }

                        // 为每个意图创建一条记录，包含合并后的所有测试步骤
                        mergedList.Add(new TerminologyMergedModel
                        {
                            Id = intent.Id?.ToString(),
                            ProjectId = null,
                            Word = intent.IntentName, // IntentName 对应 Word
                            Explaination = mergedTestSteps, // 合并所有测试步骤
                            FirstChar = string.IsNullOrEmpty(intent.IntentName) ? null : intent.IntentName[0].ToString(),
                            MCPTool = null,
                            IsIntent = true, // 标记为意图数据
                            IntentId = intent.Id?.ToString(),
                            TestcaseId = testId,
                            SuiteName = suiteName
                        });
                    }
                }

                // 3. 根据查询参数过滤
                if (!string.IsNullOrEmpty(param.Word))
                {
                    mergedList = mergedList.Where(x => x.Word != null && x.Word.Contains(param.Word)).ToList();
                }

                // 根据 isIntent 过滤
                if (param.isIntent.HasValue)
                {
                    if (param.isIntent.Value)
                    {
                        // 只返回意图相关的数据
                        mergedList = mergedList.Where(x => x.IsIntent).ToList();
                    }
                    else
                    {
                        // 只返回非意图相关的数据
                        mergedList = mergedList.Where(x => !x.IsIntent).ToList();
                    }
                }
                // 如果 isIntent 为 null，返回所有数据

                // 转换分页结果为列表
                return new TData<List<TerminologyMergedModel>>
                {
                    Tag = 1,
                    Message = "查询成功",
                    Data = mergedList,
                    Total = mergedList.Count,
                };
            }
            catch (Exception ex)
            {
                return new TData<List<TerminologyMergedModel>>
                {
                    Tag = 0,
                    Message = "获取数据失败，请稍后重试",
                    Data = new List<TerminologyMergedModel>()
                };
            }
        }
        /// <summary>
        /// 
        /// </summary>
        /// <param name="id"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<TerminologyEntity>> Get(long id)
        {
            var result = await terminologyBLL.GetEntity(id);
            return result;
        }
        /// <summary>
        /// 
        /// </summary>
        /// <param name="ids"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> Del(string ids)
        {
            var result = await terminologyBLL.DeleteForm(ids);
            return result;
        }
        /// <summary>
        /// 
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdate(CreateOrUpdateParam entity)
        {
            if (entity == null)
            {
                return new TData<string>
                {
                    Tag = 0,
                    Message = "参数不能为空",
                    Data = ""
                };
            }
            var existWords = await terminologyBLL.GetList(new TerminologyListParam { ProjectId=entity.ProjectId,Word=entity.Word});

            if (existWords.Data.Count > 0 && existWords.Data.Any(x=>x.Word.ToLower()==entity.Word.ToLower()) && existWords.Data.All(x => x.Id != entity.Id.ParseToLong()))
            {
                return new TData<string>
                {
                    Tag = 0,
                    Message = $"参数:{entity.Word} 重复",
                    Data = ""
                };
            }
            if (!string.IsNullOrEmpty(entity.Id))
            {
                var exist = await terminologyBLL.GetEntity(entity.Id.ParseToLong());
                if (exist.Data != null)
                {
                    exist.Data.MCPTool = entity.MCPTool;
                    exist.Data.Word = entity.Word;
                    exist.Data.Explaination = entity.Explaination;
                    exist.Data.FirstChar = entity.Word[0];
                    return await terminologyBLL.SaveForm(exist.Data);
                }
                else
                {
                    return new TData<string> { Tag = 0, Message = "Id 无效" };
                }
            }
            var result = await terminologyBLL.SaveForm(new TerminologyEntity
            {
                ProjectId = entity.ProjectId.ParseToLong(),
                MCPTool = entity.MCPTool,
                Word = entity.Word,
                Explaination = entity.Explaination,
                FirstChar = entity.Word[0],
            });
            return result;
        }
    }
}
