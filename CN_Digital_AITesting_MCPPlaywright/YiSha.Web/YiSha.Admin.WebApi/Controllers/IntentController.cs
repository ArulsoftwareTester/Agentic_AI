using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.Intent;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.Intent;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// Intent接口
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class IntentController : ControllerBase
    {
        private IntentBLL intentBLL = new IntentBLL();
        private IntentMappingBLL intentMappingBLL = new IntentMappingBLL();

        #region 意图管理

        /// <summary>
        /// 获取所有Intent列表（不分页）
        /// </summary>
        /// <param name="caseId">用例ID（可选）</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<IntentModel>>> GetAllIntentList(string caseId)
        {
            IntentListParam param = new IntentListParam();
            if (!string.IsNullOrEmpty(caseId))
            {
                if (long.TryParse(caseId, out long testcaseId))
                {
                    param.TestcaseId = testcaseId;
                }
            }

            var result = await intentBLL.GetList(param);
            var intentModels = new List<IntentModel>();

            if (result.Data != null && result.Data.Any())
            {
                intentModels = result.Data.Select(x => new IntentModel
                {
                    Id = x.Id?.ToString(),
                    TestcaseId = x.TestcaseId.ToString(),
                    IntentName = x.IntentName,
                    Role = x.Role
                }).ToList();
            }

            return new TData<List<IntentModel>> { Tag = result.Tag, Message = result.Message, Data = intentModels };
        }

        /// <summary>
        /// 获取Intent详情
        /// </summary>
        /// <param name="id">意图ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<IntentModel>> GetIntentEntity(string id)
        {
            if (string.IsNullOrEmpty(id))
            {
                return new TData<IntentModel> { Tag = 0, Message = "id不能为空" };
            }

            if (!long.TryParse(id, out long intentId))
            {
                return new TData<IntentModel> { Tag = 0, Message = "id格式错误" };
            }

            var result = await intentBLL.GetEntity(intentId);
            if (result.Data == null)
            {
                return new TData<IntentModel> { Tag = 0, Message = "数据不存在" };
            }

            var intentModel = new IntentModel
            {
                Id = result.Data.Id?.ToString(),
                TestcaseId = result.Data.TestcaseId.ToString(),
                IntentName = result.Data.IntentName,
                Role = result.Data.Role
            };

            return new TData<IntentModel> { Tag = result.Tag, Message = result.Message, Data = intentModel };
        }

        /// <summary>
        /// 创建或更新Intent
        /// </summary>
        /// <param name="input"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdateIntent(IntentCreateOrUpdateInput input)
        {
            if (string.IsNullOrEmpty(input.IntentName))
            {
                return new TData<string> { Tag = 0, Message = "IntentName不能为空" };
            }

            IntentListParam param = new IntentListParam { TestcaseId = input.TestcaseId };
            var existingIntents = await intentBLL.GetList(param);
            if (existingIntents.Data != null && existingIntents.Data.Any(x => x.IntentName == input.IntentName && x.Id != input.Id))
            {
                return new TData<string> { Tag = 0, Message = "该用例下已存在相同名称的意图" };
            }

            var intentEntity = new IntentEntity
            {
                Id = input.Id,
                TestcaseId = input.TestcaseId,
                IntentName = input.IntentName,
                Role = input.Role
            };

            var result = await intentBLL.SaveForm(intentEntity);
            if (result.Tag != 1)
            {
                return result;
            }

            if (!string.IsNullOrEmpty(input.TestStep))
            {
                var steps = input.TestStep.Split(';', StringSplitOptions.RemoveEmptyEntries)
                    .Select(s => s.Trim())
                    .Where(s => !string.IsNullOrEmpty(s))
                    .ToList();

                if (steps.Any())
                {
                    if (intentEntity.Id.HasValue)
                    {
                        var oldMappings = await intentMappingBLL.GetList(new IntentMappingListParam { IntentId = intentEntity.Id.Value });
                        if (oldMappings.Data != null && oldMappings.Data.Any())
                        {
                            string mappingIds = string.Join(",", oldMappings.Data.Select(x => x.Id));
                            await intentMappingBLL.DeleteForm(mappingIds);
                        }
                    }

                    var mappingEntities = new List<IntentMappingEntity>();
                    for (int i = 0; i < steps.Count; i++)
                    {
                        mappingEntities.Add(new IntentMappingEntity
                        {
                            IntentId = intentEntity.Id.Value,
                            TestStep = steps[i],
                            SortOrder = i + 1
                        });
                    }

                    var mappingResult = await BatchCreateOrUpdateIntentMapping(mappingEntities);
                    if (mappingResult.Tag != 1)
                    {
                        if (intentEntity.Id.HasValue)
                        {
                            try { await intentBLL.DeleteForm(intentEntity.Id.Value.ToString()); } catch { }
                        }
                        return new TData<string> { Tag = 0, Message = $"保存测试步骤失败：{mappingResult.Message}" };
                    }
                }
            }

            return result;
        }

        /// <summary>
        /// 删除Intent（同时删除关联的意图映射）
        /// </summary>
        /// <param name="ids">意图ID，多个用逗号分隔</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteIntent(string ids)
        {
            if (string.IsNullOrEmpty(ids))
            {
                return new TData { Tag = 0, Message = "ids不能为空" };
            }

            long[] idArr = ids.Split(',').Select(x => long.Parse(x)).ToArray();

            // 先删除关联的IntentMapping
            foreach (var id in idArr)
            {
                var mappings = await intentMappingBLL.GetList(new IntentMappingListParam { IntentId = id });
                if (mappings.Data != null && mappings.Data.Any())
                {
                    string mappingIds = string.Join(",", mappings.Data.Select(x => x.Id));
                    await intentMappingBLL.DeleteForm(mappingIds);
                }
            }

            // 再删除Intent
            return await intentBLL.DeleteForm(ids);
        }

        /// <summary>
        /// 获取Intent详情及其关联的测试步骤
        /// </summary>
        /// <param name="intentName">意图名称（可选，用于模糊查询）</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<IntentWithMappingsListModel>> GetIntentWithMappings(string intentName = null)
        {
            try
            {
                // 参数验证
                if (!string.IsNullOrEmpty(intentName) && intentName.Length > 100)
                {
                    return new TData<IntentWithMappingsListModel> { Tag = 0, Message = "意图名称长度不能超过100个字符" };
                }

                List<IntentEntity> intentEntities = new List<IntentEntity>();

                // 获取所有数据
                var param = new IntentListParam();
                var intentList = await intentBLL.GetList(param);
                intentEntities = intentList.Data?.ToList();

                if (intentEntities == null || !intentEntities.Any())
                {
                    return new TData<IntentWithMappingsListModel> { Tag = 0, Message = "暂无意图数据" };
                }

                // 如果提供了intentName，进行模糊查询过滤
                if (!string.IsNullOrEmpty(intentName))
                {
                    intentEntities = intentEntities.Where(x => x.IntentName.Contains(intentName)).ToList();

                    if (!intentEntities.Any())
                    {
                        return new TData<IntentWithMappingsListModel> { Tag = 0, Message = "未找到匹配的意图" };
                    }
                }

                // 批量获取所有关联的IntentMapping
                var intentIds = intentEntities.Select(x => x.Id.Value).ToList();
                var mappingResult = await intentMappingBLL.GetListByIntentIds(intentIds);
                var allMappings = mappingResult.Data ?? new List<IntentMappingEntity>();
                
                // 按IntentId分组
                var mappingsByIntentId = allMappings.GroupBy(x => x.IntentId)
                                                  .ToDictionary(g => g.Key, g => g.ToList());

                // 构建返回列表
                var intentWithMappingsList = new List<IntentWithMappingsModel>();
                foreach (var intentEntity in intentEntities)
                {
                    // 构建IntentModel
                    var intentModel = new IntentModel
                    {
                        Id = intentEntity.Id?.ToString(),
                        TestcaseId = intentEntity.TestcaseId.ToString(),
                        IntentName = intentEntity.IntentName,
                        Role = intentEntity.Role
                    };

                    // 获取关联的IntentMapping列表
                    var mappingModels = new List<IntentMappingModel>();
                    if (mappingsByIntentId.TryGetValue(intentEntity.Id.Value, out var mappings))
                    {
                        mappingModels = mappings.Select(x => new IntentMappingModel
                        {
                            Id = x.Id?.ToString(),
                            IntentId = x.IntentId.ToString(),
                            TestStep = x.TestStep,
                            SortOrder = x.SortOrder,
                        }).ToList();
                    }

                    // 构建单个意图及其映射模型
                    var intentWithMappings = new IntentWithMappingsModel
                    {
                        Intent = intentModel,
                        Mappings = mappingModels
                    };
                    intentWithMappingsList.Add(intentWithMappings);
                }

                // 构建返回模型
                var resultModel = new IntentWithMappingsListModel
                {
                    Intents = intentWithMappingsList,
                    TotalCount = intentWithMappingsList.Count
                };

                return new TData<IntentWithMappingsListModel> { Tag = 1, Data = resultModel, Message = "查询成功" };
            }
            catch (Exception ex)
            {
                return new TData<IntentWithMappingsListModel> { Tag = 0, Message = $"操作失败：{ex.Message}" };
            }
        }

        #endregion

        #region 意图映射管理

        /// <summary>
        /// 获取所有绑定Intent的测试步骤（不分页）
        /// </summary>
        /// <param name="intentId">意图ID（可选）</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<IntentMappingEntity>>> GetAllIntentMappingList(string intentId)
        {
            IntentMappingListParam param = new IntentMappingListParam();
            if (!string.IsNullOrEmpty(intentId))
            {
                if (long.TryParse(intentId, out long id))
                {
                    param.IntentId = id;
                }
            }
            return await intentMappingBLL.GetList(param);
        }

        /// <summary>
        /// 获取测试步骤详情
        /// </summary>
        /// <param name="id">意图映射ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<IntentMappingEntity>> GetIntentMappingEntity(string id)
        {
            if (string.IsNullOrEmpty(id))
            {
                return new TData<IntentMappingEntity> { Tag = 0, Message = "id不能为空" };
            }

            if (!long.TryParse(id, out long mappingId))
            {
                return new TData<IntentMappingEntity> { Tag = 0, Message = "id格式错误" };
            }

            var result = await intentMappingBLL.GetEntity(mappingId);
            if (result.Data == null)
            {
                return new TData<IntentMappingEntity> { Tag = 0, Message = "数据不存在" };
            }

            return result;
        }

        /// <summary>
        /// 批量创建或更新测试步骤
        /// </summary>
        /// <param name="entities">意图映射实体列表</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> BatchCreateOrUpdateIntentMapping(List<IntentMappingEntity> entities)
        {
            var result = new TData();
            try
            {
                if (entities == null || entities.Count == 0)
                {
                    result.Tag = 0;
                    result.Message = "数据不能为空";
                    return result;
                }

                // 2. 批量验证IntentId是否存在
                var intentIds = entities.Select(e => e.IntentId).Distinct().ToList();
                var intentList = await intentBLL.GetList(new IntentListParam { IntentIds = intentIds });
                var existingIntentIds = new HashSet<long>();
                if (intentList.Data != null)
                {
                    existingIntentIds = intentList.Data
                        .Where(i => i.Id.HasValue)
                        .Select(i => i.Id.Value)
                        .ToHashSet();
                }
                
                // 3. 验证输入数据
                var validEntities = new List<IntentMappingEntity>();
                var errorMessages = new List<string>();
                
                for (int i = 0; i < entities.Count; i++)
                {
                    var entity = entities[i];
                    var index = i + 1;
                    
                    if (entity.IntentId == 0)
                    {
                        errorMessages.Add($"第{index}条数据：IntentId不能为空");
                        continue;
                    }

                    if (!existingIntentIds.Contains(entity.IntentId))
                    {
                        errorMessages.Add($"第{index}条数据：IntentId {entity.IntentId} 不存在");
                        continue;
                    }

                    if (string.IsNullOrEmpty(entity.TestStep))
                    {
                        errorMessages.Add($"第{index}条数据：TestStep不能为空");
                        continue;
                    }

                    if (entity.TestStep.Length > 1000)
                    {
                        errorMessages.Add($"第{index}条数据：TestStep长度不能超过1000个字符");
                        continue;
                    }

                    if (entity.SortOrder < 0)
                    {
                        errorMessages.Add($"第{index}条数据：SortOrder不能为负数");
                        continue;
                    }

                    validEntities.Add(entity);
                }

                if (errorMessages.Any())
                {
                    result.Tag = 0;
                    result.Message = $"数据验证失败：{string.Join("；", errorMessages.Take(5))}";
                    return result;
                }

                var savedEntityIds = new List<string>();
                try
                {
                    foreach (var entity in validEntities)
                    {
                        var saveResult = await intentMappingBLL.SaveForm(entity);
                        if (saveResult.Tag != 1)
                        {
                            foreach (var savedId in savedEntityIds)
                            {
                                try { await intentMappingBLL.DeleteForm(savedId); } catch { }
                            }
                            result.Tag = 0;
                            result.Message = saveResult.Message ?? "Save failed";
                            return result;
                        }
                        savedEntityIds.Add(entity.Id.ParseToString());
                    }
                }
                catch (Exception ex)
                {
                    foreach (var savedId in savedEntityIds)
                    {
                        try { await intentMappingBLL.DeleteForm(savedId); } catch { }
                    }
                    result.Tag = 0;
                    result.Message = $"Save failed: {ex.Message}";
                    return result;
                }
                
                result.Tag = 1;
                result.Message = $"批量保存成功，共保存{savedEntityIds.Count}条数据";
                return result;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = $"操作失败：{ex.Message}";
                return result;
            }
        }

        /// <summary>
        /// 删除绑定的测试步骤
        /// </summary>
        /// <param name="ids">意图映射ID，多个用逗号分隔</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteIntentMapping(string ids)
        {
            if (string.IsNullOrEmpty(ids))
            {
                return new TData { Tag = 0, Message = "ids不能为空" };
            }

            return await intentMappingBLL.DeleteForm(ids);
        }

        #endregion
    }
}