using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    public class WriteBackBLL
    {
        private readonly TestCaseBLL _testCaseBLL = new TestCaseBLL();
        private readonly CaseArchiveBLL _caseArchiveBLL = new CaseArchiveBLL();
        private readonly CaseTempBLL _caseTempBLL = new CaseTempBLL();
        private readonly LockTestCaseQueryBLL _lockBLL = new LockTestCaseQueryBLL();
        private readonly TestCaseVariableBLL _testCaseVariableBLL = new TestCaseVariableBLL();
        private readonly TestCaseRunHistoryEntityBLL _runHistoryBLL = new TestCaseRunHistoryEntityBLL();
        private readonly TestCaseVariableManager _variableManager = new TestCaseVariableManager();
        private readonly TestCaseRunResultBLL _runResultBLL = new TestCaseRunResultBLL();
        private readonly IBatchLockProcessor _batchLockProcessor = new BatchLockProcessor();
        private readonly IStepLockProcessor _stepLockProcessor;

        public WriteBackBLL()
        {
            _stepLockProcessor = new StepLockProcessor(_batchLockProcessor);
        }

        private const int WRITEBACK_LOCK_STEPNO = -9999;
        private const string WRITEBACK_LOCK_MARKER = "WriteBack";
        private static readonly TimeSpan WRITEBACK_LOCK_TIMEOUT = TimeSpan.FromMinutes(30);

        public async Task<TData<string>> WriteBackStandardStepsAsync(
            long testCaseId,
            long suiteId,
            string targetSteps,
            string targetTestCaseDetail,
            string targetExpectedResult)
        {
            var result = new TData<string>();

            try
            {
                var lockAcquired = await AcquireWriteBackLockAsync(testCaseId);
                if (!lockAcquired)
                {
                    result.Tag = 0;
                    result.Message = "Write-back is already in progress for this test case";
                    return result;
                }

                try
                {
                    var testCaseResult = await _testCaseBLL.GetEntity(testCaseId);
                    if (testCaseResult?.Data == null)
                    {
                        result.Tag = 0;
                        result.Message = "Test case not found";
                        return result;
                    }

                    var testCase = testCaseResult.Data;

                    var runningValidation = await ValidateNotRunningAsync(testCaseId);
                    if (runningValidation != null)
                    {
                        result.Tag = 0;
                        result.Message = runningValidation;
                        return result;
                    }

                    var archiveId = await ArchiveTestCaseAsync(testCase);
                    if (archiveId <= 0)
                    {
                        result.Tag = 0;
                        result.Message = "Failed to save archive";
                        return result;
                    }

                    var caseTempId = await CreateCaseTempFromTestCaseAsync(testCase, targetSteps, targetTestCaseDetail, targetExpectedResult, archiveId);

                    var currentTestCase = await _testCaseBLL.GetEntity(testCaseId);
                    if (currentTestCase?.Data != null && currentTestCase.Data.CaseArchiveId != testCase.CaseArchiveId)
                    {
                        LogHelper.Error($"Concurrent modification detected for test case {testCaseId}: expected CaseArchiveId={testCase.CaseArchiveId}, actual={currentTestCase.Data.CaseArchiveId}");
                        result.Tag = 0;
                        result.Message = "Test case was modified by another operation. Please retry.";
                        return result;
                    }

                    testCase.TestCaseDetail = targetTestCaseDetail;
                    if (!string.IsNullOrEmpty(targetSteps))
                    {
                        /* P-Platform-Persist: targetSteps 来自 Python 写回（整体覆盖 TSC），
                         * 覆盖前把 existing TSC 的顶层 "platform" 键带入，避免写回丢平台路由标记 */
                        testCase.TestStepComplete = PreservePlatformOnWriteBack(
                            testCase.TestStepComplete, targetSteps);
                    }
                    testCase.ExpectedResult = targetExpectedResult;
                    testCase.CaseArchiveId = archiveId;
                    testCase.CasetempId = caseTempId;
                    testCase.IsWriteBackCompleted = true;

                    string contentForMd5 = $"{testCase.ProjectId}|{testCase.TestName}|{testCase.ExpectedResult}|{testCase.TestCaseDetail}";
                    testCase.MD5 = SecurityHelper.MD5Encrypt(contentForMd5);

                    var updateResult = await _testCaseBLL.SaveForm(testCase);
                    if (updateResult.Tag != 1)
                    {
                        LogHelper.Error($"Write-back TestCase update failed for {testCaseId}, archive {archiveId} was created but not linked");
                        result.Tag = 0;
                        result.Message = "Failed to update test case";
                        return result;
                    }

                    /* Spec: genphase-testscript-lifecycle-closure/spec.md
                     * TestStepComplete has been updated → invalidate cached GenPhase_TestScript
                     * on RunResult records for this TestCaseId so next run regenerates
                     * via full generation path (not diffing against stale previous version).
                     * Pass suiteId for scope filter; environmentId=0 to clear all environments
                     * because TestCaseEntity.TestStepComplete is the master template shared
                     * across all environments under this suite. */
                    await _runResultBLL.ClearGenPhaseTestScriptByTestCaseIdAsync(testCaseId, suiteId, 0);

                    await ClearLocksAfterWriteBackAsync(testCaseId);

                    await SyncVariablesWithWriteBackAsync(testCaseId, suiteId, targetSteps);

                    await CascadeToRunHistoryAsync(testCaseId, targetTestCaseDetail, targetSteps, targetExpectedResult);

                    result.Tag = 1;
                    result.Message = "Write-back completed successfully";
                    result.Data = testCaseId.ToString();
                }
                finally
                {
                    await ReleaseWriteBackLockAsync(testCaseId);
                }
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "Write-back failed: " + ex.Message;
                LogHelper.Error(ex);
            }

            return result;
        }

        /// <summary>
        /// P-Platform-Persist: 写回整体覆盖 TSC 前的平台键保留。
        /// existing TSC 解码后含顶层 "platform" 键且 targetSteps 根不含时，注入到 target；
        /// targetSteps 若非合法 JSON 则原样返回（与现状一致，不处理非 JSON 载体）。
        /// </summary>
        private static string PreservePlatformOnWriteBack(string existingTsc, string targetSteps)
            => TestPlatformHelper.PreservePlatformOnOverwrite(existingTsc, targetSteps);

        private async Task<string> ValidateNotRunningAsync(long testCaseId)
        {
            try
            {
                var runHistoryResult = await _runHistoryBLL.GetList(new TestCaseRunHistoryParam
                {
                    TestCaseId = testCaseId
                });

                if (runHistoryResult?.Data != null)
                {
                    var runningRecord = runHistoryResult.Data.FirstOrDefault(r =>
                        r.RunStatus == TestCaseRunStatus.Running ||
                        r.RunStatus == TestCaseRunStatus.NoStart);

                    if (runningRecord != null)
                    {
                        return $"Test case is currently running (RunStatus={runningRecord.RunStatus}, RunGuid={runningRecord.RunGuid}). Write-back is not allowed.";
                    }
                }
                return null;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"ValidateNotRunning failed for test case {testCaseId}", ex);
                return $"Unable to verify running status for test case {testCaseId}: {ex.Message}";
            }
        }

        public async Task<long> ArchiveTestCaseAsync(TestCaseEntity testCase)
        {
            try
            {
                var archive = new CaseArchiveEntity
                {
                    ProjectId = testCase.ProjectId,
                    TestId = testCase.TestId,
                    TestName = testCase.TestName,
                    TestCaseDetail = testCase.TestCaseDetail,
                    TestStepComplete = testCase.TestStepComplete,
                    Module = testCase.Module,
                    Priority = testCase.Priority,
                    ExpectedResult = testCase.ExpectedResult,
                    Preconditions = testCase.Preconditions,
                    RoleId = testCase.RoleId,
                    FileUploadId = testCase.FileUploadId,
                    OptimizeBatchLogId = testCase.OptimizeBatchLogId,
                    MD5 = testCase.MD5
                };

                var archiveResult = await _caseArchiveBLL.SaveForm(archive);
                if (archiveResult.Tag == 1)
                {
                    LogHelper.Info($"Archived test case {testCase.Id} to CaseArchive {archive.Id}");
                    return archive.Id ?? 0;
                }

                LogHelper.Error($"Failed to archive test case {testCase.Id}: {archiveResult.Message}");
                return 0;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"ArchiveTestCaseAsync failed for test case {testCase.Id}", ex);
                return 0;
            }
        }

        public async Task<long> CreateCaseTempFromTestCaseAsync(
            TestCaseEntity testCase,
            string targetSteps,
            string targetTestCaseDetail,
            string targetExpectedResult,
            long archiveId)
        {
            try
            {
                var caseTemp = new CaseTempEntity
                {
                    ProjectId = testCase.ProjectId,
                    FileUploadId = testCase.FileUploadId,
                    TestId = testCase.TestId,
                    TestName = testCase.TestName,
                    TestCaseDetail = targetTestCaseDetail,
                    TestStepComplete = targetSteps,
                    Module = testCase.Module,
                    Priority = testCase.Priority,
                    ExpectedResult = targetExpectedResult,
                    Preconditions = testCase.Preconditions,
                    RoleId = testCase.RoleId,
                    CaseArchiveId = archiveId,
                    OptimizeBatchLogId = testCase.OptimizeBatchLogId,
                    ReasonsOptimization = "Write-back: standard steps replaced original steps"
                };

                var tempResult = await _caseTempBLL.SaveForm(caseTemp);
                if (tempResult.Tag == 1)
                {
                    LogHelper.Info($"Created CaseTemp {caseTemp.Id} for test case {testCase.Id}");
                    return caseTemp.Id ?? 0;
                }

                LogHelper.Error($"Failed to create CaseTemp for test case {testCase.Id}: {tempResult.Message}");
                return 0;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"CreateCaseTempFromTestCaseAsync failed for test case {testCase.Id}", ex);
                return 0;
            }
        }

        public async Task ClearLocksAfterWriteBackAsync(long testCaseId, List<int> modifiedStepNos = null)
        {
            try
            {
                if (modifiedStepNos != null && modifiedStepNos.Any())
                {
                    await _stepLockProcessor.SelectiveUnlockByStepNosAsync(testCaseId, modifiedStepNos, "WriteBack", LockClearingPolicyEnum.ConfirmRequired);
                }
                else
                {
                    var allLocksResult = await _lockBLL.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId });
                    if (allLocksResult?.Data != null)
                    {
                        foreach (var lockRecord in allLocksResult.Data)
                        {
                            if (lockRecord.TestSteps == WRITEBACK_LOCK_MARKER && lockRecord.StepNo == WRITEBACK_LOCK_STEPNO)
                                continue;
                            await _lockBLL.DeleteForm(lockRecord.Id.ToString());
                        }
                    }
                    await _batchLockProcessor.ConsolidateAsync(testCaseId);
                    LogHelper.Info($"[LockAudit] Full unlock after WriteBack: TestCaseId={testCaseId}, Policy=ConfirmRequired");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"ClearLocksAfterWriteBackAsync failed for test case {testCaseId}", ex);
            }
        }

        public async Task SyncVariablesWithWriteBackAsync(long testCaseId, long suiteId, string targetSteps, bool clearResolvedValues = true)
        {
            try
            {
                var steps = DecodeProcessedSteps(targetSteps);

                if (steps != null && steps.Any())
                {
                    var extractedVariables = _variableManager.ExtractVariablesFromSteps(steps);
                    var existingVariablesResult = await _testCaseVariableBLL.GetList(new TestCaseVariableListParam { TestCaseId = testCaseId });
                    var existingOriginalValueMap = BuildExistingOriginalValueMap(existingVariablesResult?.Data);
                    var existingVarMap = BuildExistingVarMap(existingVariablesResult?.Data);
                    var stepContractTypeMap = await BuildStepContractTypeMap(testCaseId, suiteId);

                    await AutoGenerateAndSaveContractsAsync(testCaseId, suiteId, steps, extractedVariables, existingOriginalValueMap, existingVarMap, stepContractTypeMap);
                }

                if (clearResolvedValues)
                {
                    await ClearResolvedValuesAsync(testCaseId);
                }

                LogHelper.Info($"Synced variables for test case {testCaseId} after write-back (clearResolvedValues={clearResolvedValues})");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"SyncVariablesWithWriteBackAsync failed for test case {testCaseId}", ex);
            }
        }

        private List<TestCaseSteps> DecodeProcessedSteps(string targetSteps)
        {
            if (string.IsNullOrEmpty(targetSteps))
            {
                return null;
            }

            string jsonContent = targetSteps;
            if (SecurityHelper.IsBase64String(targetSteps))
            {
                jsonContent = SecurityHelper.Base64Decoded(targetSteps);
            }

            try
            {
                var testStepEntity = Newtonsoft.Json.JsonConvert.DeserializeObject<TestStepEntity>(jsonContent);
                return testStepEntity?.steps?.ToList();
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"DecodeProcessedSteps: Failed to decode TestStepComplete as JSON: {ex.Message}");
                return null;
            }
        }

        private Dictionary<string, string> BuildExistingOriginalValueMap(List<TestCaseVariableEntity> existingVariables)
        {
            var map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

            if (existingVariables == null)
            {
                return map;
            }

            foreach (var ev in existingVariables)
            {
                if (!string.IsNullOrEmpty(ev.UserVarName) && !string.IsNullOrEmpty(ev.OriginalValue))
                {
                    if (!map.ContainsKey(ev.UserVarName))
                    {
                        map[ev.UserVarName] = ev.OriginalValue;
                    }
                }
            }

            return map;
        }

        private Dictionary<string, VariableContractTypeEnum> BuildExistingVarMap(List<TestCaseVariableEntity> existingVariables)
        {
            var map = new Dictionary<string, VariableContractTypeEnum>(StringComparer.OrdinalIgnoreCase);

            if (existingVariables == null)
            {
                return map;
            }

            foreach (var ev in existingVariables)
            {
                if (!string.IsNullOrEmpty(ev.UserVarName) && ev.ContractType.HasValue)
                {
                    if (!map.ContainsKey(ev.UserVarName))
                    {
                        map[ev.UserVarName] = ev.ContractType.Value;
                    }
                }
            }

            return map;
        }

        // Phase B: read from TestCaseVariable table, not TSC step fields
        private async Task<Dictionary<int, TestCaseVariableEntity>> BuildStepContractTypeMap(long testCaseId, long suiteId)
        {
            var map = new Dictionary<int, TestCaseVariableEntity>();

            var variablesResult = await _testCaseVariableBLL.GetByTestCaseId(testCaseId, suiteId);
            var variables = variablesResult?.Data;
            if (variables == null)
            {
                return map;
            }

            foreach (var entity in variables)
            {
                if (!entity.step_no.HasValue) continue;
                if (!entity.ContractType.HasValue || string.IsNullOrEmpty(entity.UserVarName)) continue;

                // Front-end manages a single contract per step_no; keep first occurrence per step_no
                if (!map.ContainsKey(entity.step_no.Value))
                {
                    map[entity.step_no.Value] = entity;
                }
            }

            return map;
        }

        private async Task AutoGenerateAndSaveContractsAsync(
            long testCaseId,
            long suiteId,
            List<TestCaseSteps> steps,
            List<string> extractedVariables,
            Dictionary<string, string> existingOriginalValueMap,
            Dictionary<string, VariableContractTypeEnum> existingVarMap,
            Dictionary<int, TestCaseVariableEntity> stepContractTypeMap)
        {
            var builtinManager = GlobalContext.ServiceProvider?.GetService<BuiltinVariableManager>() ?? BuiltinVariableManager.Instance;
            var testCaseService = new YiSha.Service.AIMCPPlaywright.TestCaseService();

            HashSet<string> existingOutVarNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            if (suiteId > 0)
            {
                var testCaseVariableService = new YiSha.Service.AIMCPPlaywright.TestCaseVariableService();
                var outVars = await testCaseVariableService.GetBySuiteId(suiteId, VariableContractTypeEnum.Out);
                foreach (var ov in outVars)
                {
                    if (!string.IsNullOrEmpty(ov.UserVarName))
                        existingOutVarNames.Add(ov.UserVarName);
                }
            }

            var autoContracts = new YiSha.Model.APIInput.TestCase.VariableContracts
            {
                Variables = new List<YiSha.Model.APIInput.TestCase.VariableContract>()
            };

            var seenVarNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

            foreach (var step in steps)
            {
                if (!string.IsNullOrEmpty(step.parameter))
                {
                    var userVarName = step.parameter.Trim();
                    if (!string.IsNullOrEmpty(userVarName) && !builtinManager.IsBuiltinVariable(userVarName))
                    {
                        if (!TestCaseVariableManager.IsValidVariableName(userVarName))
                        {
                            LogHelper.Warn($"WriteBack AutoGenerate: step.parameter '{userVarName}' is not a valid variable name, skipping. Step={step.step_no}");
                            continue;
                        }
                        if (seenVarNames.Contains(userVarName)) continue;
                        seenVarNames.Add(userVarName);

                        VariableContractTypeEnum resolvedContractType;
                        if (step.contractType.HasValue)
                        {
                            resolvedContractType = step.contractType.Value;
                        }
                        else if (existingVarMap.TryGetValue(userVarName, out var existingType))
                        {
                            resolvedContractType = existingType;
                        }
                        else if (stepContractTypeMap.TryGetValue(step.step_no, out var stepVar) && stepVar.ContractType.HasValue)
                        {
                            resolvedContractType = stepVar.ContractType.Value;
                        }
                        else
                        {
                            resolvedContractType = VariableContractTypeEnum.In;
                            LogHelper.Warn($"WriteBack AutoGenerate: step.parameter '{userVarName}' has no contractType, defaulting to In. Step={step.step_no}");
                        }

                        string originalValue;
                        if (resolvedContractType == VariableContractTypeEnum.In)
                        {
                            if (existingOriginalValueMap.TryGetValue(userVarName, out var existingOrigValue) && !string.IsNullOrEmpty(existingOrigValue))
                            {
                                originalValue = existingOrigValue;
                            }
                            else
                            {
                                originalValue = _variableManager.ExtractOriginalValueFromStep(userVarName, step.action, step.expectation, testCaseService, builtinManager);
                            }
                        }
                        else
                        {
                            if (existingOriginalValueMap.TryGetValue(userVarName, out var existingOutOrigValue) && !string.IsNullOrEmpty(existingOutOrigValue))
                            {
                                originalValue = existingOutOrigValue;
                            }
                            else
                            {
                                originalValue = _variableManager.ExtractOriginalValueFromStep(userVarName, step.action, step.expectation, testCaseService, builtinManager);
                                if (string.IsNullOrEmpty(originalValue))
                                {
                                    originalValue = "{" + userVarName + "}";
                                }
                            }
                        }

                        autoContracts.Variables.Add(new YiSha.Model.APIInput.TestCase.VariableContract
                        {
                            ContractType = resolvedContractType.ToString(),
                            UserVarName = userVarName,
                            step_no = step.step_no,
                            OriginalValue = originalValue
                        });

                        LogHelper.Info($"WriteBack AutoGenerate: Using step.parameter '{userVarName}' as UserVarName for step {step.step_no}, ContractType={resolvedContractType}, OriginalValue={originalValue}");
                    }
                    continue;
                }

                var textsToCheck = new[] { step.action, step.expectation };
                foreach (var text in textsToCheck)
                {
                    if (string.IsNullOrEmpty(text)) continue;
                    var foundVars = testCaseService.ExtractVariablesFromText(text);
                    foreach (var varName in foundVars)
                    {
                        if (seenVarNames.Contains(varName)) continue;
                        if (builtinManager.IsBuiltinVariable(varName)) continue;
                        if (!TestCaseVariableManager.IsValidVariableName(varName)) continue;
                        seenVarNames.Add(varName);

                        VariableContractTypeEnum resolvedContractType;
                        if (existingVarMap.TryGetValue(varName, out var existingType))
                        {
                            resolvedContractType = existingType;
                        }
                        else if (stepContractTypeMap.TryGetValue(step.step_no, out var stepVar)
                                 && stepVar.ContractType.HasValue
                                 && string.Equals(stepVar.UserVarName, varName, StringComparison.OrdinalIgnoreCase))
                        {
                            resolvedContractType = stepVar.ContractType.Value;
                        }
                        else if (existingOutVarNames.Contains(varName))
                        {
                            resolvedContractType = VariableContractTypeEnum.In;
                        }
                        else
                        {
                            resolvedContractType = VariableContractTypeEnum.Out;
                        }

                        autoContracts.Variables.Add(new YiSha.Model.APIInput.TestCase.VariableContract
                        {
                            ContractType = resolvedContractType.ToString(),
                            UserVarName = varName,
                            step_no = step.step_no
                        });
                    }
                }
            }

            if (autoContracts.Variables.Any())
            {
                _variableManager.UpdateVariableContracts(testCaseId, autoContracts.Variables, extractedVariables, steps);

                foreach (var contract in autoContracts.Variables)
                {
                    if (existingOriginalValueMap.TryGetValue(contract.UserVarName, out var preservedValue))
                    {
                        contract.OriginalValue = preservedValue;
                        LogHelper.Info($"Preserved OriginalValue for {contract.UserVarName}: {preservedValue}");
                    }
                }

                var contractsJson = Newtonsoft.Json.JsonConvert.SerializeObject(autoContracts);
                await _testCaseVariableBLL.SaveVariableContracts(testCaseId, suiteId, contractsJson);
            }
        }

        private async Task ClearResolvedValuesAsync(long testCaseId)
        {
            var resolvedValueService = new YiSha.Business.AIMCPPlaywright.VariableResolvedValueService();
            await resolvedValueService.ClearAllResolvedValuesAsync(testCaseId, _testCaseVariableBLL);
        }

        public async Task CascadeToRunHistoryAsync(long testCaseId, string testCaseDetail, string testStepComplete, string expectedResult)
        {
            try
            {
                // RunHistory 是历史快照，应保持不可变。
                // WriteBack 只应更新 TestCaseEntity，不应级联修改 RunHistory 的 TestStepComplete。
                // 之前的实现会修改非 Finished 状态的 RunHistory，导致 EditView 显示的步骤内容
                // 与 RunView（RunResult 表）不一致。
                //
                // 修复：不再修改任何 RunHistory 记录的 TestStepComplete/TestCaseDetail/ExpectedResult。
                // 只做 Lock 整理（ConsolidateAsync），因为 WriteBack 会清除锁。
                await _batchLockProcessor.ConsolidateAsync(testCaseId);
                LogHelper.Info($"[LockAudit] Consolidated IsLockQuery after WriteBack for TestCaseId={testCaseId} (RunHistory TestStepComplete preserved, not cascaded)");

                LogHelper.Info($"WriteBack cascade skipped for RunHistory records (preserving historical snapshots) for test case {testCaseId}");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"CascadeToRunHistoryAsync failed for test case {testCaseId}", ex);
            }
        }

        private async Task<bool> AcquireWriteBackLockAsync(long testCaseId)
        {
            var existingLocksResult = await _lockBLL.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId });
            if (existingLocksResult?.Data != null)
            {
                var writeBackLock = existingLocksResult.Data
                    .FirstOrDefault(l => l.TestSteps == WRITEBACK_LOCK_MARKER && l.StepNo == WRITEBACK_LOCK_STEPNO);

                if (writeBackLock != null)
                {
                    if (writeBackLock.BaseCreateTime.HasValue &&
                        DateTime.Now - writeBackLock.BaseCreateTime.Value < WRITEBACK_LOCK_TIMEOUT)
                    {
                        return false;
                    }

                    await _lockBLL.DeleteForm(writeBackLock.Id.ToString());
                }
            }

            var lockEntity = new LockTestCaseQueryEntity
            {
                TestCaseId = testCaseId,
                TestSteps = WRITEBACK_LOCK_MARKER,
                StepNo = WRITEBACK_LOCK_STEPNO,
                IsStepLock = false
            };
            await _lockBLL.SaveForm(lockEntity);
            return true;
        }

        private async Task ReleaseWriteBackLockAsync(long testCaseId)
        {
            try
            {
                var existingLocksResult = await _lockBLL.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId });
                if (existingLocksResult?.Data != null)
                {
                    var writeBackLock = existingLocksResult.Data
                        .FirstOrDefault(l => l.TestSteps == WRITEBACK_LOCK_MARKER && l.StepNo == WRITEBACK_LOCK_STEPNO);

                    if (writeBackLock != null)
                    {
                        await _lockBLL.DeleteForm(writeBackLock.Id.ToString());
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"ReleaseWriteBackLockAsync failed for test case {testCaseId}", ex);
            }
        }
    }
}
