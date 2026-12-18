using System;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2026-03-31 16:21
    /// 描 述：业务类
    /// </summary>
    public class MCPToolBLL
    {
        private MCPToolService mCPToolService = new MCPToolService();
        private readonly IStepLockProcessor _stepLockProcessor = new StepLockProcessor(new BatchLockProcessor());

        #region 获取数据
        public async Task<TData<List<MCPToolEntity>>> GetList(MCPToolListParam param)
        {
            TData<List<MCPToolEntity>> obj = new TData<List<MCPToolEntity>>();
            obj.Data = await mCPToolService.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<MCPToolEntity>>> GetPageList(MCPToolListParam param, Pagination pagination)
        {
            TData<List<MCPToolEntity>> obj = new TData<List<MCPToolEntity>>();
            obj.Data = await mCPToolService.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<MCPToolEntity>> GetEntity(long id)
        {
            TData<MCPToolEntity> obj = new TData<MCPToolEntity>();
            obj.Data = await mCPToolService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region 提交数据
        public async Task<TData<string>> SaveForm(MCPToolEntity entity)
        {
            TData<string> obj = new TData<string>();
            await mCPToolService.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await mCPToolService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region 私有方法

        public async Task<TData<List<AffectedTestCaseInfo>>> GetAffectedStepsAsync(long mcpToolId)
        {
            var result = new TData<List<AffectedTestCaseInfo>>();
            try
            {
                var mcpToolEntity = await mCPToolService.GetEntity(mcpToolId);
                if (mcpToolEntity == null)
                {
                    result.Tag = 0;
                    result.Message = "MCP Tool 不存在";
                    return result;
                }
                string mcpToolName = mcpToolEntity.ToolName;

                var relationshipBLL = new MCPToolTestCaseStepRelationshipBLL();
                var relationships = await relationshipBLL.GetList(new MCPToolTestCaseStepRelationshipListParam { MCPToolId = mcpToolId });

                if (relationships.Data == null || !relationships.Data.Any())
                {
                    result.Data = new List<AffectedTestCaseInfo>();
                    result.Tag = 1;
                    return result;
                }

                var lockTestCaseQueryBLL = new LockTestCaseQueryBLL();
                var testCaseBLL = new TestCaseBLL();

                var affectedTestCaseIds = relationships.Data.Select(r => r.TestCaseId).Distinct().ToList();
                var affectedList = new List<AffectedTestCaseInfo>();

                foreach (var testCaseId in affectedTestCaseIds)
                {
                    var testCaseEntity = await testCaseBLL.GetEntity(testCaseId);
                    if (testCaseEntity.Data == null || string.IsNullOrEmpty(testCaseEntity.Data.TestStepComplete))
                    {
                        continue;
                    }

                    var stepNos = ParseStepNosByMcpToolName(testCaseEntity.Data.TestStepComplete, mcpToolName);
                    if (!stepNos.Any())
                    {
                        continue;
                    }

                    var lockRecords = await lockTestCaseQueryBLL.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId });
                    bool isStepLocked = lockRecords.Data?.Any(l => l.IsStepLock && stepNos.Contains(l.StepNo)) ?? false;

                    affectedList.Add(new AffectedTestCaseInfo
                    {
                        TestCaseId = testCaseId,
                        TestName = testCaseEntity.Data.TestName ?? string.Empty,
                        AffectedStepNos = stepNos.OrderBy(n => n).ToList(),
                        IsStepLocked = isStepLocked
                    });
                }

                result.Data = affectedList;
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
            }
            return result;
        }

        private List<int> ParseStepNosByMcpToolName(string testStepCompleteBase64, string mcpToolName)
        {
            var stepNos = new List<int>();
            try
            {
                var decoded = SecurityHelper.Base64Decoded(testStepCompleteBase64);
                var testStepObj = Newtonsoft.Json.JsonConvert.DeserializeObject<TestStepEntity>(decoded);
                if (testStepObj?.steps != null)
                {
                    foreach (var step in testStepObj.steps)
                    {
                        if (!string.IsNullOrEmpty(step.mcptool) &&
                            step.mcptool.Equals(mcpToolName, StringComparison.OrdinalIgnoreCase))
                        {
                            if (step.step_no > 0 && !stepNos.Contains(step.step_no))
                            {
                                stepNos.Add(step.step_no);
                            }
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"解析 TestStepComplete 获取 MCP Tool 步骤失败: {ex.Message}", ex);
            }
            return stepNos;
        }

        public async Task<TData<SelectiveUnlockResult>> SelectiveUnlockAffectedStepsAsync(long mcpToolId)
        {
            var result = new TData<SelectiveUnlockResult>();
            try
            {
                var affectedResult = await GetAffectedStepsAsync(mcpToolId);
                if (affectedResult.Tag != 1 || affectedResult.Data == null)
                {
                    result.Tag = 0;
                    result.Message = affectedResult.Message ?? "查询受影响步骤失败";
                    return result;
                }

                var lockedAffectedCases = affectedResult.Data.Where(a => a.IsStepLocked).ToList();
                if (!lockedAffectedCases.Any())
                {
                    result.Data = new SelectiveUnlockResult { UnlockedTestCaseCount = 0, UnlockedStepCount = 0, Details = new List<TestCaseUnlockDetail>() };
                    result.Tag = 1;
                    return result;
                }

                var allDetails = new List<TestCaseUnlockDetail>();
                int totalUnlockedSteps = 0;

                foreach (var affectedCase in lockedAffectedCases)
                {
                    var unlockResult = await _stepLockProcessor.SelectiveUnlockAsync(affectedCase.TestCaseId, affectedCase.AffectedStepNos);
                    if (unlockResult.Tag == 1 && unlockResult.Data != null)
                    {
                        totalUnlockedSteps += unlockResult.Data.UnlockedStepCount;
                        allDetails.AddRange(unlockResult.Data.Details);
                    }
                }

                result.Data = new SelectiveUnlockResult
                {
                    UnlockedTestCaseCount = lockedAffectedCases.Count,
                    UnlockedStepCount = totalUnlockedSteps,
                    Details = allDetails
                };
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
            }
            return result;
        }

        #endregion
    }
}
