using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCaseResult;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Service.AIMCPPlaywright;
using Newtonsoft.Json;
using System.Linq;
using System.Text.RegularExpressions;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    ///
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    [LogCollectionFilter]
    public class TestCaseRunResultController : ControllerBase
    {
        TestCaseRunResultBLL testCaseRunResultBLL = new TestCaseRunResultBLL();
        TestCaseBLL testCaseBLL = new TestCaseBLL();
        TestCaseRunResultVideoBLL testCaseRunResultVideoBLL = new TestCaseRunResultVideoBLL();
        TestCaseRunHistoryEntityBLL testCaseRunHistoryBLL = new TestCaseRunHistoryEntityBLL();
        MCPToolTestCaseStepRelationshipBLL mCPToolTestCaseStepRelationshipBLL = new MCPToolTestCaseStepRelationshipBLL();
        TestCaseVariableBLL testCaseVariableBLL = new TestCaseVariableBLL();
        LockTestCaseQueryBLL lockTestCaseQueryBLL = new LockTestCaseQueryBLL();
        /// <summary>
        /// 插入运行结果
        /// </summary>
        /// <param name="input"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> Create(TestCaseRunResultCreateInput input)
        {
            // 【Lock 模式特殊处理】
            // Lock 模式下，GenPhase_TestScript 应该从 LockTestCaseQueryEntity 获取，而不是从前端传递
            string genPhaseTestScript = input.GenPhase_TestScript;

            /* Tier B: 用 RunGuid 对应的 RunHistory.IsLockQuery + SuiteId，不再读 Case.IsLockQuery */
            long suiteIdForLock = 0;
            bool isLockMode = false;
            if (!string.IsNullOrEmpty(input.BatchDetailId))
            {
                var rh = await testCaseRunHistoryBLL.GetEntityByRunGuid(input.BatchDetailId);
                if (rh?.Data != null)
                {
                    isLockMode = rh.Data.IsLockQuery;
                    suiteIdForLock = rh.Data.SuiteId;
                }
            }

            if (isLockMode)
            {
                var lockParam = new LockTestCaseQueryListParam
                {
                    TestCaseId = input.TestCaseId.ParseToLong(),
                    SuiteId = suiteIdForLock
                };
                var lockResult = await lockTestCaseQueryBLL.GetList(lockParam);
                if (lockResult.Data != null && lockResult.Data.Any())
                {
                    var lockEntity = lockResult.Data.FirstOrDefault();
                    if (lockEntity != null && !string.IsNullOrEmpty(lockEntity.GenPhase_TestScript))
                    {
                        genPhaseTestScript = lockEntity.GenPhase_TestScript;
                        LogHelper.Info($"Lock 模式: 从 LockTestCaseQueryEntity 获取 GenPhase_TestScript (SuiteId={suiteIdForLock})");
                    }
                }
            }
            
            await testCaseRunResultBLL.SaveForm(new TestCaseRunResultEntity
            {
                RunGuid = input.BatchDetailId,
                Scheme = input.Scheme,
                Certificate = input.Certificate,
                TestCase = input.TestCase,
                TestScript = input.TestScript,
                TestSteps = input.TestSteps,
                ExpectResult = input.ExpectResult,
                ActualResult = input.ActualResult,
                MCPToolCallName = input.MCPToolCallName,
                MCPToolCallInput = input.MCPToolCallInput,
                UseMCPToolCall = input.UseMCPToolCall,
                DomeFileUrl = input.DomeFileUrl,
                ScreenShortUrl = input.ScreenShortUrl,
                EnvironmentId = input.EnvironmentId.ParseToLong(),
                TestCaseId = input.TestCaseId.ParseToLong(),
                GenPhase_TestScript = genPhaseTestScript  // 使用处理后的 GenPhase_TestScript
            });

            if (!string.IsNullOrEmpty(input.VariableContracts))
            {
                LogHelper.Info($"TestCaseRunResult callback: skipping Out variable ResolvedValue update (handled by PreExec), TestCaseId={input.TestCaseId}");
            }

            var closedLoopService = new ClosedLoopService();
            _ = Task.Run(async () =>
            {
                try
                {
                    await closedLoopService.TryCloseLoopAsync(
                        input.BatchDetailId, input.TestSteps, input.ActualResult,
                        input.TestCaseId.ParseToLong(), input.EnvironmentId.ParseToLong());
                }
                catch (Exception ex)
                {
                    LogHelper.Error($"ClosedLoop failed: TestCaseId={input.TestCaseId}, {ex.Message}");
                }
            });

            return new TData() { Tag = 1 };
        }

        // 变量契约JSON结构
        private class VariableContracts
        {
            public List<VariableContract> Variables { get; set; }
        }

        private class VariableContract
        {
            public string ContractType { get; set; }
            public string UserVarName { get; set; }
            public string OriginalValue { get; set; }
        }
        /// <summary>
        /// 获取当前批次最后一条记录的 dome url
        /// </summary>
        /// <param name="BatchDetailId"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<string>> GetLastDomeFileUrl(string BatchDetailId)
        {
            var lastEntity = await testCaseRunResultBLL.GetLastEntity(BatchDetailId);
            return new TData<string> { Tag = 1, Data = lastEntity?.Data?.DomeFileUrl };
        }
        /// <summary>
        /// 获取运行结果列表
        /// </summary>
        /// <param name="param">查询参数</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<TestCaseRunResultEntity>>> GetList(TestCaseRunResultListParam param)
        {
            var output = await testCaseRunResultBLL.GetList(param);
            return output;
        }
        /// <summary>
        /// 获取运行结果
        /// </summary>
        /// <param name="TestCaseId"></param>
        /// <param name="environmentId">环境ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<TestCaseRunResultOutput>> GetTestCaseRunResult(string TestCaseId, string environmentId, string suiteId = "0")
        {
            TestCaseRunResultOutput output = new TestCaseRunResultOutput();
            output.StepsDetail = new List<TestCaseRunResultOutPutEntity>();
            output.ScreenShortList = new List<string>();

            var testCaseEntity = await testCaseRunHistoryBLL.GetEntity(TestCaseId.ParseToLong(), environmentId.ParseToLong(), suiteId.ParseToLong());
            if (testCaseEntity.Data == null)
            {
                var tcEntity = await testCaseBLL.GetEntity(TestCaseId.ParseToLong());
                if (tcEntity?.Data != null)
                {
                    var steps = TryParseTestStepComplete(tcEntity.Data.TestStepComplete);
                    if (steps != null)
                    {
                        output.Steps = steps;
                        output.TestStepsOptimized = true;
                    }
                }
                return new TData<TestCaseRunResultOutput> { Tag = 1, Data = output };
            }
            if (string.IsNullOrEmpty(testCaseEntity.Data.RunGuid)) //测试用例没有运行过
            {
                // Read TSC from TestCase (Phase A migration)
                var tc = await testCaseBLL.GetEntity(testCaseEntity.Data.TestCaseId);
                if (!string.IsNullOrEmpty(tc?.Data?.TestStepComplete))  //测试用例已经标准化了
                {
                    output.TestStepsOptimized = true;
                    try
                    {
                        var decodedString = SecurityHelper.Base64Decoded(tc.Data.TestStepComplete);
                        var StepEntity = JsonConvert.DeserializeObject<TestStepEntity>(decodedString);
                        if (StepEntity != null)
                        {
                            output.Steps = StepEntity.steps;

                            var variableContracts = await testCaseVariableBLL.GetByTestCaseId(testCaseEntity.Data.TestCaseId);
                            var stepNoToContractType = new Dictionary<int, VariableContractTypeEnum>();
                            var paramToContractTypes = new Dictionary<string, List<VariableContractTypeEnum>>(StringComparer.OrdinalIgnoreCase);
                            if (variableContracts.Data != null)
                            {
                                foreach (var contract in variableContracts.Data)
                                {
                                    if (contract.ContractType.HasValue && contract.step_no.HasValue && contract.step_no.Value > 0)
                                    {
                                        stepNoToContractType[contract.step_no.Value] = contract.ContractType.Value;
                                    }

                                    if (!string.IsNullOrEmpty(contract.UserVarName) && contract.ContractType.HasValue)
                                    {
                                        if (!paramToContractTypes.ContainsKey(contract.UserVarName))
                                        {
                                            paramToContractTypes[contract.UserVarName] = new List<VariableContractTypeEnum>();
                                        }
                                        paramToContractTypes[contract.UserVarName].Add(contract.ContractType.Value);
                                    }
                                }
                            }

                            if (output.Steps != null)
                            {
                                foreach (var step in output.Steps)
                                {
                                    if (step.contractType.HasValue) continue;

                                    if (stepNoToContractType.TryGetValue(step.step_no, out var contractTypeByStepNo))
                                    {
                                        step.contractType = contractTypeByStepNo;
                                        continue;
                                    }

                                    if (!string.IsNullOrEmpty(step.parameter) &&
                                        paramToContractTypes.TryGetValue(step.parameter, out var contractTypeCandidates))
                                    {
                                        var uniqueTypes = contractTypeCandidates.Distinct().ToList();
                                        if (uniqueTypes.Count == 1)
                                        {
                                            step.contractType = uniqueTypes[0];
                                        }
                                    }
                                }
                            }
                        }
                    }
                    catch (JsonReaderException ex)
                    {
                        LogHelper.Error("解析TestStepComplete JSON失败: " + ex.Message);
                        // JSON格式错误，继续执行，不影响其他功能
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Error("处理TestStepComplete失败: " + ex.Message);
                        // 其他错误，继续执行
                    }
                }
                else //测试用例没有运行过，且没有标准化测试步骤
                {
                    var tcEntity = await testCaseBLL.GetEntity(testCaseEntity.Data.TestCaseId);
                    if (tcEntity?.Data != null)
                    {
                        var steps = TryParseTestStepComplete(tcEntity.Data.TestStepComplete);
                        if (steps != null)
                        {
                            output.Steps = steps;
                            output.TestStepsOptimized = true;
                        }
                        else
                        {
                            output.TestStepsOptimized = false;
                        }
                    }
                    else
                    {
                        output.TestStepsOptimized = false;
                    }
                }
                return new TData<TestCaseRunResultOutput> { Tag = 1, Data = output };
            }
            else
            {
                /* P-Fix-RunResultOrdering: use RunGuid (current run only) instead of LogicalRunGuid (all runs).
                 * Previous code used LogicalRunGuid which returns records from ALL runs with the same
                 * logical id. Multiple Run Standard executions would mix old+new run results, and
                 * GetList has no ORDER BY → SQL Server returns records in non-deterministic order →
                 * step 9's error could appear at index 0 → rendered as step 1's result.
                 * Fix: query by RunGuid to get ONLY the current run's records.
                 *
                 * P-Perf-SlowApi: 使用 GetListForApiView 而非 GetList，通过 EF Core 投影排除
                 * TestScript（5.5MB/19条）和 GenPhase_TestScript 大字段，将 7-10秒慢查询降到 100ms 级别。
                 * API 只使用 Id/TestSteps/ExpectResult/ActualResult/ScreenShortUrl/DomeFileUrl/
                 * UseMCPToolCall/MCPToolCallInput 等小字段，不需要 TestScript/GenPhase_TestScript。 */
                /* P-Fix-QueryByLogicalRunGuid: query RunResult by LogicalRunGuid (stable identity)
                 * instead of RunGuid (instance identity).
                 *
                 * Previous code queried by RunGuid. But RunGuid changes on every run (see
                 * OrchestratorEngine P-Fix-RunGuidAlwaysNew). If a RunHistory has been reused
                 * (same TestCaseId+EnvironmentId+SuiteId), the current RunGuid is the NEW value
                 * while historical RunResult records still have the OLD RunGuid value. Querying
                 * by the current RunGuid would return 0 records.
                 *
                 * LogicalRunGuid is the stable identity: created once in RunHistoryFactory and
                 * preserved across all subsequent runs of the same three-tuple. All RunResult
                 * records (regardless of which run instance produced them) share the same
                 * LogicalRunGuid.
                 *
                 * This ensures RunResult visibility even when RunGuid has been regenerated.
                 *
                 * P-Perf-SlowApi: uses GetListForApiView (EF Core projection) to exclude large
                 * TestScript/GenPhase_TestScript fields. */
                var runResultList = await testCaseRunResultBLL.GetListForApiView(
                    new TestCaseRunResultListParam
                    {
                        LogicalRunGuid = testCaseEntity.Data.LogicalRunGuid,
                        EnvironmentId = environmentId.ParseToLong()
                    });
                var result = runResultList;

                /* P-Fix-RunGuidFallbackWhenLogicalMissing: LRG 查询为空时回退按 RunGuid 查询。
                 * 场景：同一 RunGuid 被多个 RunHistory 行共享（如 UI Drift Recovery 克隆行，
                 * 2026-09-15 批次实测 175/199 套件行 LRG 无 RunResult 记录）。RunResult 行的
                 * LogicalRunGuid 是执行时按 RunGuid 反查解析到的那个行身份，克隆行的 LRG
                 * 永远查不到记录，详情页因此显示"无运行结果"。RunGuid 是本次物理 run 的
                 * 身份，按它回退查到的就是同一次 run 的步骤结果，语义安全。 */
                if ((result?.Data == null || result.Data.Count == 0)
                    && !string.IsNullOrEmpty(testCaseEntity.Data.RunGuid))
                {
                    result = await testCaseRunResultBLL.GetListForApiView(
                        new TestCaseRunResultListParam
                        {
                            RunGuid = testCaseEntity.Data.RunGuid,
                            EnvironmentId = environmentId.ParseToLong()
                        });
                    if (result?.Data?.Count > 0)
                    {
                        LogHelper.Info($"[RunResult] LRG query empty, fell back to RunGuid: " +
                            $"TestCaseId={testCaseEntity.Data.TestCaseId}, SuiteId={suiteId}, " +
                            $"RunGuid={testCaseEntity.Data.RunGuid}, rows={result.Data.Count}");
                    }
                }

                if (result != null && result.Data != null && result.Data.Count > 0)
                {
                    output.Started = true;
                    output.RunGuid = testCaseEntity.Data.RunGuid;
                    output.LogicalRunGuid = testCaseEntity.Data.LogicalRunGuid;
                    output.RunBatchGuid = testCaseEntity.Data.RunBatchGuid;
                    bool ContainStart = false;
                    bool ContainEnd = false;
                    
                    // 获取变量契约（从数据库）
                    var variableContracts = await testCaseVariableBLL.GetByTestCaseId(testCaseEntity.Data.TestCaseId);
                    var stepNoToContractType = new Dictionary<int, VariableContractTypeEnum>();
                    var paramToContractTypes = new Dictionary<string, List<VariableContractTypeEnum>>(StringComparer.OrdinalIgnoreCase);
                    if (variableContracts.Data != null)
                    {
                        foreach (var contract in variableContracts.Data)
                        {
                            if (contract.ContractType.HasValue && contract.step_no.HasValue && contract.step_no.Value > 0)
                            {
                                stepNoToContractType[contract.step_no.Value] = contract.ContractType.Value;
                            }

                            if (!string.IsNullOrEmpty(contract.UserVarName) && contract.ContractType.HasValue)
                            {
                                if (!paramToContractTypes.ContainsKey(contract.UserVarName))
                                {
                                    paramToContractTypes[contract.UserVarName] = new List<VariableContractTypeEnum>();
                                }
                                paramToContractTypes[contract.UserVarName].Add(contract.ContractType.Value);
                            }
                        }
                    }
                    
                    /* P-Fix-StaleRunHistorySteps: TestCaseEntity.TSC is the master (Phase A
                     * migration — saves and harness write only there). RunHistory.TSC is a frozen
                     * audit snapshot; reading it first made edited / re-harnessed steps revert to
                     * the old step count after refresh. Snapshot is now only a fallback. */
                    if (output.Steps == null)
                    {
                        var tcEntity = await testCaseBLL.GetEntity(testCaseEntity.Data.TestCaseId);
                        if (tcEntity?.Data != null)
                        {
                            var steps = TryParseTestStepComplete(tcEntity.Data.TestStepComplete);
                            if (steps != null)
                            {
                                output.Steps = steps;
                                output.TestStepsOptimized = true;
                                foreach (var step in output.Steps)
                                {
                                    if (step.contractType.HasValue) continue;
                                    if (stepNoToContractType.TryGetValue(step.step_no, out var contractTypeByStepNo))
                                    {
                                        step.contractType = contractTypeByStepNo;
                                        continue;
                                    }
                                    if (!string.IsNullOrEmpty(step.parameter) &&
                                        paramToContractTypes.TryGetValue(step.parameter, out var contractTypeCandidates))
                                    {
                                        var uniqueTypes = contractTypeCandidates.Distinct().ToList();
                                        if (uniqueTypes.Count == 1)
                                        {
                                            step.contractType = uniqueTypes[0];
                                        }
                                    }
                                }
                            }
                        }
                    }

#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                    if (output.Steps == null && !string.IsNullOrEmpty(testCaseEntity.Data.TestStepComplete))
                    {
                        try
                        {
                            var decodedString = SecurityHelper.Base64Decoded(testCaseEntity.Data.TestStepComplete);
#pragma warning restore CS0618
                            var StepEntity = JsonConvert.DeserializeObject<TestStepEntity>(decodedString);
                            if (StepEntity != null)
                            {
                                output.Steps = StepEntity.steps;
                                
                                // 更新步骤的 contractType（按 step_no 优先匹配，避免同名参数覆盖）
                                foreach (var step in output.Steps)
                                {
                                    if (step.contractType.HasValue)
                                    {
                                        continue;
                                    }

                                    if (stepNoToContractType.TryGetValue(step.step_no, out var contractTypeByStepNo))
                                    {
                                        step.contractType = contractTypeByStepNo;
                                        continue;
                                    }

                                    if (!string.IsNullOrEmpty(step.parameter) && 
                                        paramToContractTypes.TryGetValue(step.parameter, out var contractTypeCandidates))
                                    {
                                        var uniqueTypes = contractTypeCandidates.Distinct().ToList();
                                        if (uniqueTypes.Count == 1)
                                        {
                                            step.contractType = uniqueTypes[0];
                                        }
                                    }
                                }
                            }
                        }
                        catch
                        {
                            // 忽略解析错误
                        }
                    }
                    
                    // 构建步骤索引映射（用于查找 ContractType）
                    var stepActionMap = new Dictionary<string, List<int>>(StringComparer.OrdinalIgnoreCase);
                    if (output.Steps != null)
                    {
                        for (int i = 0; i < output.Steps.Count; i++)
                        {
                            var step = output.Steps[i];
                            if (!string.IsNullOrEmpty(step.action))
                            {
                                if (!stepActionMap.ContainsKey(step.action))
                                {
                                    stepActionMap[step.action] = new List<int>();
                                }
                                stepActionMap[step.action].Add(i);
                            }
                        }
                    }
                    
                    var nonAuxiliaryStepIds = result.Data
                        .Where(tc => !StepClassificationHelper.IsAuxiliaryStep(tc.TestSteps ?? string.Empty) && tc.Id.HasValue)
                        .Select(tc => tc.Id.Value)
                        .Distinct()
                        .ToList();
                    Dictionary<long, MCPToolTestCaseStepRelationshipEntity> mcpToolStepRelationMap = new();
                    if (nonAuxiliaryStepIds.Any())
                    {
                        var mcpBatchResult = await mCPToolTestCaseStepRelationshipBLL.GetListByTestCaseStepIds(nonAuxiliaryStepIds);
                        if (mcpBatchResult.Data != null)
                        {
                            mcpToolStepRelationMap = mcpBatchResult.Data
                                .GroupBy(x => x.TestCaseStepId)
                                .ToDictionary(g => g.Key, g => g.First());
                        }
                    }

                    int sequentialStepIndex = 0;

                    foreach (var testCase in result.Data)
                    {
                        // 设置MCP工具相关字段
                        output.UseMCPToolCall = testCase.UseMCPToolCall == 1;
                        if (!string.IsNullOrEmpty(testCase.MCPToolCallInput))
                        {
                            output.MCPToolCallInput = testCase.MCPToolCallInput;
                        }

                        if ((testCase.TestSteps ?? string.Empty).Contains("Workflow formatted prompt words") && !output.TestStepsOptimized)
                        {
                            output.TestStepsOptimized = true;
                            try
                            {
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
                                var decodedScript = SecurityHelper.Base64Decoded(testCaseEntity.Data.TestStepComplete);
#pragma warning restore CS0618
                                var StepEntity = JsonConvert.DeserializeObject<TestStepEntity>(decodedScript);
                                /* P-Fix-StaleRunHistorySteps: snapshot only when TestCase.TSC gave nothing. */
                                if (StepEntity != null && output.Steps == null)
                                {
                                    output.Steps = StepEntity.steps;
                                    
                                    // 更新步骤的 contractType（按 step_no 优先匹配，避免同名参数覆盖）
                                    foreach (var step in output.Steps)
                                    {
                                        // 已有值时不覆盖（TestStepComplete 中的 contractType 优先）
                                        if (step.contractType.HasValue)
                                        {
                                            continue;
                                        }

                                        if (stepNoToContractType.TryGetValue(step.step_no, out var contractTypeByStepNo))
                                        {
                                            step.contractType = contractTypeByStepNo;
                                            continue;
                                        }

                                        // 回退：仅当该参数名在数据库里只有一种 ContractType 时才回填
                                        if (!string.IsNullOrEmpty(step.parameter) &&
                                            paramToContractTypes.TryGetValue(step.parameter, out var contractTypeCandidates))
                                        {
                                            var uniqueTypes = contractTypeCandidates.Distinct().ToList();
                                            if (uniqueTypes.Count == 1)
                                            {
                                                step.contractType = uniqueTypes[0];
                                            }
                                        }
                                    }
                                }
                            }
                            catch (JsonReaderException ex)
                            {
                                LogHelper.Error("解析TestScript JSON失败: " + ex.Message);
                                // JSON格式错误，继续执行，不影响其他功能
                            }
                            catch (Exception ex)
                            {
                                LogHelper.Error("处理TestScript失败: " + ex.Message);
                                // 其他错误，继续执行
                            }
                        }
                        if ((testCase.TestSteps ?? string.Empty).StartsWith("start") && !ContainStart)
                        {
                            ContainStart = true;
                        }
                        if ((testCase.TestSteps ?? string.Empty).StartsWith("end") && !ContainEnd)
                        {
                            ContainEnd = true;
                            output.VideoSaved = true;
                            output.ScriptGenerated = true;
                            output.VideoUrl = testCase.DomeFileUrl;
                        }
                        if (!string.IsNullOrEmpty(testCase.ScreenShortUrl))
                        {
                            output.ScreenShortList.AddRange(testCase.ScreenShortUrl.Split(",", System.StringSplitOptions.RemoveEmptyEntries));
                        }
                        if (!StepClassificationHelper.IsAuxiliaryStep(testCase.TestSteps ?? string.Empty))
                        {
                            // P-Fix-StepOffset: parse original step number from TestSteps text.
                            // TestSteps format: "9. Scroll to..." → step_no = 9.
                            // Without this, frontend uses StepsDetail[i] (index-based) which breaks
                            // when auxiliary steps are filtered (index != step_no - 1).
                            int parsedStepNo = 0;
                            var stepNoMatch = Regex.Match(testCase.TestSteps ?? string.Empty, @"^\s*(\d+)\s*[.:：)]");
                            if (stepNoMatch.Success && int.TryParse(stepNoMatch.Groups[1].Value, out var sn))
                            {
                                parsedStepNo = sn;
                            }

                            // 检查是否为MCP工具步骤
                            bool isMCPTool = false;
                            string mcpToolId = null;

                            if (testCase.Id.HasValue && mcpToolStepRelationMap.TryGetValue(testCase.Id.Value, out var mcpRelation))
                            {
                                isMCPTool = true;
                                mcpToolId = mcpRelation.MCPToolId.ToString();
                            }
                            
                            // 获取 ContractType
                            VariableContractTypeEnum? contractType = null;
                            if (output.Steps != null)
                            {
                                var normalizedStepText = NormalizeStepTextForMatching(testCase.TestSteps);
                                int matchedIndex = -1;

                                // 1) 优先按原文匹配 action
                                if (stepActionMap.TryGetValue(testCase.TestSteps, out var exactMatchIndexes) && exactMatchIndexes.Any())
                                {
                                    matchedIndex = exactMatchIndexes.First();
                                }
                                // 2) 再按去掉 "1. " 前缀后的文本匹配
                                else if (!string.IsNullOrEmpty(normalizedStepText) &&
                                         stepActionMap.TryGetValue(normalizedStepText, out var normalizedMatchIndexes) &&
                                         normalizedMatchIndexes.Any())
                                {
                                    matchedIndex = normalizedMatchIndexes.First();
                                }

                                if (matchedIndex >= 0 && matchedIndex < output.Steps.Count)
                                {
                                    contractType = output.Steps[matchedIndex].contractType;
                                    if (matchedIndex >= sequentialStepIndex)
                                    {
                                        sequentialStepIndex = matchedIndex + 1;
                                    }
                                }
                                // 3) 最后兜底按执行顺序匹配
                                else if (sequentialStepIndex < output.Steps.Count)
                                {
                                    contractType = output.Steps[sequentialStepIndex].contractType;
                                    sequentialStepIndex++;
                                }
                            }

                            var stepScreenshots = new List<string>();
                            if (!string.IsNullOrEmpty(testCase.ScreenShortUrl))
                            {
                                stepScreenshots = testCase.ScreenShortUrl.Split(",", System.StringSplitOptions.RemoveEmptyEntries).ToList();
                            }

                            output.StepsDetail.Add(new TestCaseRunResultOutPutEntity
                            {
                                StepNo = parsedStepNo,
                                TestSteps = testCase.TestSteps,
                                ExpectResult = testCase.ExpectResult,
                                ActualResult = SecurityHelper.Base64Decoded(testCase.ActualResult),
                                IsMCPTool = isMCPTool,
                                MCPToolId = mcpToolId,
                                ContractType = contractType,
                                ScreenShortUrls = stepScreenshots
                            });

                        }
                    }
                    //if (ContainStart && ContainEnd)// 因为dify 可能出现登录卡住浏览器，不关闭浏览器，所以 调整为有end就算结束
                    if (ContainEnd)
                    {
                        output.Finished = true;
                    }
                    // Fallback: NL-driven cases may not have "start"/"end" marker steps,
                    // so ContainEnd alone is insufficient. When the run is in a terminal
                    // state (Finished), mark output.Finished=true so the frontend (e.g.
                    // Ghost Hint polling in useRunMonitor) can react to the completed run.
                    if (!output.Finished && testCaseEntity.Data.RunStatus == TestCaseRunStatus.Finished)
                    {
                        output.Finished = true;
                    }
                    if (testCaseEntity.Data.RunResult == TestCaseRunResult.Cancelled)
                    {
                        output.Finished = true;
                    }
                    // Fix: 即使有 TestCaseRunResult 记录，也要检查 RunResult=Failure 并设置 FailureMessage
                    // 否则监控脚本/前端会因 failure_msg 为空而误判为 PASS（如 L1 verify 失败但 MCP 返回 status:passed）
                    if (testCaseEntity.Data.RunResult == TestCaseRunResult.Failure)
                    {
                        output.FailurePhase = DetectFailurePhase(testCaseEntity.Data);
                        output.FailureMessage = BuildFailureMessage(testCaseEntity.Data);
                        output.FailureSuggestion = BuildFailureSuggestion(testCaseEntity.Data);
                    }
                }
                else
                {
                    /* RunHistory 存在但尚无 TestCaseRunResult 记录
                       (Orchestrator 正在 Phase1/Phase2 执行中，尚未写入步骤结果)
                       必须设置 Started=true + RunGuid/RunBatchGuid，否则前端认为运行未开始 */
                    output.Started = testCaseEntity.Data.RunStatus == TestCaseRunStatus.Running;
                    output.RunGuid = testCaseEntity.Data.RunGuid;
                    output.RunBatchGuid = testCaseEntity.Data.RunBatchGuid;

                    var tcEntity = await testCaseBLL.GetEntity(testCaseEntity.Data.TestCaseId);
                    if (tcEntity?.Data != null)
                    {
                        var steps = TryParseTestStepComplete(tcEntity.Data.TestStepComplete);
                        if (steps != null)
                        {
                            output.Steps = steps;
                            output.TestStepsOptimized = true;
                        }
                    }

                    if (testCaseEntity.Data.RunResult == TestCaseRunResult.Failure
                        || testCaseEntity.Data.RunResult == TestCaseRunResult.Cancelled)
                    {
                        output.Finished = true;
                        if (testCaseEntity.Data.RunResult == TestCaseRunResult.Failure)
                        {
                            output.FailurePhase = DetectFailurePhase(testCaseEntity.Data);
                            output.FailureMessage = BuildFailureMessage(testCaseEntity.Data);
                            output.FailureSuggestion = BuildFailureSuggestion(testCaseEntity.Data);
                        }

                        output.RunBatchGuid = testCaseEntity.Data.RunBatchGuid;
                        output.RunGuid = testCaseEntity.Data.RunGuid;

                        try
                        {
                            var traceBLL = new ExecutionTraceBLL();
                            var traces = await traceBLL.GetByRunGuidAsync(testCaseEntity.Data.RunGuid);
                            if (traces.Data != null && traces.Data.Any())
                            {
                                output.ExecutionTraces = traces.Data
                                    .OrderByDescending(t => t.StartTime)
                                    .Select(t => new ExecutionTraceItem
                                    {
                                        Phase = t.Phase,
                                        Status = t.Status,
                                        DurationMs = t.DurationMs,
                                        ErrorMessage = t.ErrorMessage,
                                        Suggestion = t.Suggestion
                                    }).ToList();
                            }
                        }
                        catch (Exception traceEx)
                        {
                            LogHelper.Error($"Failed to load execution traces for RunGuid={testCaseEntity.Data.RunGuid}: {traceEx.Message}");
                        }
                    }
                }
                return new TData<TestCaseRunResultOutput> { Tag = 1, Data = output };
            }
        }

        /// <summary>
        /// 上传视频文件
        /// </summary>
        /// <param name="file"></param>
        /// <returns></returns>
        [HttpPost]

        public async Task<TData<string>> UploadFileTxt(IFormFile file)
        {
            TData<string> obj = await FileHelper.UploadFile(20, file);
            return obj;
        }
        /// <summary>
        /// 上传截图文件
        /// </summary>
        /// <param name="file"></param>
        /// <returns></returns>
        [HttpPost]

        public async Task<TData<string>> UploadFileScreenshot(IFormFile file)
        {
            TData<string> obj = await FileHelper.UploadFile(19, file);
            return obj;
        }

        private static string DetectFailurePhase(TestCaseRunHistoryEntity runHistory)
        {
            if (string.IsNullOrEmpty(runHistory.RunGuid))
                return "Pre-Submit";
#pragma warning disable CS0618 // RunHistory.TSC is read-only audit snapshot (Phase A migration)
            if (string.IsNullOrEmpty(runHistory.TestStepComplete))
#pragma warning restore CS0618
                return "Standardization";
            if (!string.IsNullOrEmpty(runHistory.PostResult))
            {
                string postResult = runHistory.PostResult;
                if (postResult.Contains("AgentAccountSecret", StringComparison.OrdinalIgnoreCase))
                    return "Agent Configuration";
                if (postResult.Contains("workflow not found", StringComparison.OrdinalIgnoreCase) ||
                    postResult.Contains("未找到匹配的工作流", StringComparison.OrdinalIgnoreCase))
                    return "Workflow Configuration";
                if (postResult.Contains("workflow", StringComparison.OrdinalIgnoreCase) ||
                    postResult.Contains("dify", StringComparison.OrdinalIgnoreCase) ||
                    postResult.Contains("api", StringComparison.OrdinalIgnoreCase))
                    return "Dify Submission";
                if (postResult.Contains("standardiz", StringComparison.OrdinalIgnoreCase) ||
                    postResult.Contains("标准化", StringComparison.OrdinalIgnoreCase))
                    return "Standardization";
                if (postResult.Contains("variable", StringComparison.OrdinalIgnoreCase) ||
                    postResult.Contains("preprocess", StringComparison.OrdinalIgnoreCase))
                    return "Variable Resolution";
            }
            if (runHistory.RunStatus == TestCaseRunStatus.Finished && runHistory.StartRunTime == null)
                return "Pre-Execution";
            return "Execution";
        }

        private static string BuildFailureMessage(TestCaseRunHistoryEntity runHistory)
        {
            var parts = new List<string>();

            if (!string.IsNullOrEmpty(runHistory.PostResult))
            {
                string postResult = runHistory.PostResult;
                if (postResult.Length > 500)
                    postResult = postResult.Substring(0, 500) + "...";
                parts.Add(postResult);
            }

            if (runHistory.StartRunTime == null)
                parts.Add("Execution never started - the Dify workflow did not begin running.");
            if (runHistory.EndRunTime == null && runHistory.StartRunTime != null)
                parts.Add("Execution started but did not complete properly.");

            return parts.Any() ? string.Join(" | ", parts) : "Unknown failure - no detailed error information available.";
        }

        private static string BuildFailureSuggestion(TestCaseRunHistoryEntity runHistory)
        {
            var phase = DetectFailurePhase(runHistory);

            return phase switch
            {
                "Standardization" => "Check if the test case description is clear and unambiguous. The AI could not convert the test steps into executable actions.",
                "Agent Configuration" => "The AgentAccountSecret is not configured for this project/environment. Go to Project Settings and configure the Agent Account Secret before running.",
                "Workflow Configuration" => "No AI workflow is configured for this project. Go to Project Settings and set up the Dify workflow before running.",
                "Dify Submission" => "Check if the Dify workflow is online and the API key is valid. Verify the workflow URL and network connectivity.",
                "Variable Resolution" => "Check if all input variables have valid values. Ensure upstream test cases have provided the required Out variables.",
                "Pre-Submit" => "The test case failed before reaching the Dify workflow. Check if the AgentAccountSecret and AIWorkFlow are configured for this project.",
                "Pre-Execution" => "The workflow was submitted but execution never started. This may indicate a Dify infrastructure issue or an invalid workflow configuration.",
                "Execution" => "The test execution ran but failed. Check the step results for details on which step failed and why.",
                _ => "Review the Execution Trace for detailed diagnostics. Check Dify workflow logs and container status."
            };
        }

        private static List<TestCaseSteps> TryParseTestStepComplete(string testStepComplete)
        {
            if (string.IsNullOrEmpty(testStepComplete)) return null;

            try
            {
                string json = testStepComplete;
                if (SecurityHelper.IsBase64String(testStepComplete))
                {
                    json = SecurityHelper.Base64Decoded(testStepComplete);
                }

                var stepEntity = JsonConvert.DeserializeObject<TestStepEntity>(json);
                return stepEntity?.steps;
            }
            catch
            {
                return null;
            }
        }

        private static string NormalizeStepTextForMatching(string text)
        {
            if (string.IsNullOrWhiteSpace(text))
            {
                return text;
            }

            return Regex.Replace(text.Trim(), @"^\d+\.\s*", string.Empty);
        }

        private readonly FailureAnalysisBLL _failureAnalysisBLL = new FailureAnalysisBLL();

        [HttpGet]
        public async Task<TData<AiAnalysisResult>> GetAiSuggestion([FromQuery] long testCaseId, [FromQuery] long suiteId)
        {
            return await _failureAnalysisBLL.GetAiSuggestionAsync(testCaseId, suiteId);
        }

        /// <summary>
        /// Phase 4 (Plugin L6): Accept an LLM-generated diagnosis and persist it
        /// to the DebugInfo table with Category=12 (LLMDiagnosis) and source="llm"
        /// tag. Invoked from AiSuggestionModal when the user clicks "Accept" on an
        /// LLM diagnosis. Per spec §0.6.2 this is optional review, not mandatory.
        /// </summary>
        [HttpPost]
        public async Task<TData> AcceptLlmDiagnosis([FromBody] AcceptLlmDiagnosisInput input)
        {
            TData obj = new TData();
            try
            {
                if (input == null || input.TestCaseId <= 0 || input.SuiteId <= 0)
                {
                    obj.Message = "TestCaseId and SuiteId are required";
                    return obj;
                }

                var debugInfoBll = new DebugInfoBLL();
                var entry = new DebugInfoEntry
                {
                    TestCaseId = input.TestCaseId,
                    TestCaseName = input.TestCaseName,
                    StepNo = null,
                    Category = ((int)DebugInfoCategory.LLMDiagnosis).ToString(),
                    Severity = (int)DebugInfoSeverity.Info,
                    Message = $"[LLM-Diagnosis] confidence={input.Confidence:F2}",
                    Detail = input.WhyItFailed ?? input.WhatFailed,
                    ActualValue = input.WhatFailed,
                    Suggestion = input.QuickFix,
                    RunGuid = input.RunGuid
                };

                await debugInfoBll.SaveDebugInfoAsync(input.SuiteId, new List<DebugInfoEntry> { entry }, input.RunGuid);
                LogHelper.Info($"[AcceptLlmDiagnosis] Saved LLM diagnosis to DebugInfo (TestCaseId={input.TestCaseId}, SuiteId={input.SuiteId}, RunGuid={input.RunGuid}, confidence={input.Confidence:F2})");

                obj.Tag = 1;
                obj.Message = "LLM diagnosis accepted and saved to DebugInfo";
            }
            catch (Exception ex)
            {
                LogHelper.Error($"AcceptLlmDiagnosis failed: {ex.Message}", ex);
                obj.Message = ex.Message;
            }
            return obj;
        }

    }

    /// <summary>
    /// Phase 4 (Plugin L6): Input DTO for the AcceptLlmDiagnosis endpoint.
    /// Carries the LLM-generated 3-section diagnosis plus metadata needed to
    /// persist it to the DebugInfo table.
    /// </summary>
    public class AcceptLlmDiagnosisInput
    {
        public long TestCaseId { get; set; }
        public long SuiteId { get; set; }
        public string TestCaseName { get; set; }
        public string RunGuid { get; set; }
        public string WhatFailed { get; set; }
        public string WhyItFailed { get; set; }
        public string QuickFix { get; set; }
        public double Confidence { get; set; }
    }
}