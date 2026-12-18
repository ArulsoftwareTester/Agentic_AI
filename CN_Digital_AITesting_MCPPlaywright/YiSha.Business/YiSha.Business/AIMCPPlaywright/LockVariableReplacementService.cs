using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright.VariableReplacement;
using YiSha.Util;
using YiSha.Model.Result.AIMCPPlaywright;
using System.Text.RegularExpressions;

namespace YiSha.Business.AIMCPPlaywright
{
    public class LockVariableReplacementService
    {
        private readonly LockTestCaseQueryBLL _lockTestCaseQueryBLL;
        private readonly TestCaseVariableService _testCaseVariableService;
        private readonly BuiltinVariableManager _builtinManager;

        public LockVariableReplacementService(
            LockTestCaseQueryBLL lockTestCaseQueryBLL,
            TestCaseVariableService testCaseVariableService,
            BuiltinVariableManager builtinManager)
        {
            _lockTestCaseQueryBLL = lockTestCaseQueryBLL ?? throw new ArgumentNullException(nameof(lockTestCaseQueryBLL));
            _testCaseVariableService = testCaseVariableService ?? throw new ArgumentNullException(nameof(testCaseVariableService));
            _builtinManager = builtinManager ?? throw new ArgumentNullException(nameof(builtinManager));
        }

        public async Task ReplaceVariablesInLockScriptsAsync(long testCaseId, long suiteId, string runGuid = null, string runBatchGuid = null)
        {
            try
            {
                LogHelper.Info($"[LockVarReplace] Start replacing variables in lock scripts: TestCaseId={testCaseId}, SuiteId={suiteId}, RunGuid={runGuid}");

                var lockResult = await _lockTestCaseQueryBLL.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });

                if (lockResult.Data == null || !lockResult.Data.Any())
                {
                    LogHelper.Warn($"[LockVarReplace] No locked steps found for TestCaseId={testCaseId}");
                    return;
                }

                LogHelper.Info($"[LockVarReplace] Found {lockResult.Data.Count} locked steps for TestCaseId={testCaseId}");

                var allVariables = await _testCaseVariableService.GetByTestCaseId(testCaseId, suiteId);
                var replacer = new UnifiedExecutionVariableReplacer(_builtinManager);

                foreach (var lockEntity in lockResult.Data)
                {
                    if (string.IsNullOrEmpty(lockEntity.GenPhase_TestScript))
                    {
                        LogHelper.Warn($"[LockVarReplace] Skipped lock step Id={lockEntity.Id}: GenPhase_TestScript is empty");
                        continue;
                    }
                    try
                    {
                        string genPhaseScript = SecurityHelper.Base64Decoded(lockEntity.GenPhase_TestScript);

                        if (string.IsNullOrEmpty(genPhaseScript))
                        {
                            LogHelper.Warn($"[LockVarReplace] Skipped lock step Id={lockEntity.Id}: decoded TestScript is empty");
                            continue;
                        }

                        // Diagnostic: check if GenPhase_TestScript contains OriginalValue patterns
                        foreach (var v in allVariables.Where(v => !string.IsNullOrEmpty(v.OriginalValue)))
                        {
                            bool hasOriginal = genPhaseScript.Contains(v.OriginalValue);
                            bool hasUserVar = genPhaseScript.Contains($"{{{v.UserVarName}}}");
                            string coreOriginal = v.OriginalValue.Trim('\'', '"').Trim('{', '}');
                            bool hasCore = !string.IsNullOrEmpty(coreOriginal) && genPhaseScript.Contains(coreOriginal);
                            LogHelper.Info($"[LockVarReplace] StepNo={lockEntity.StepNo}, Var={v.UserVarName}: OriginalValue=[{v.OriginalValue}] in GenPhase={hasOriginal}, {{UserVarName}} in GenPhase={hasUserVar}, core=[{coreOriginal}] in GenPhase={hasCore}");
                        }

                        string replacedScript = replacer.ReplaceAll(genPhaseScript, allVariables.ToList(), runBatchGuid);

                        // Diagnostic: check if replacement actually changed anything
                        bool changed = replacedScript != genPhaseScript;
                        LogHelper.Info($"[LockVarReplace] Step Id={lockEntity.Id}, StepNo={lockEntity.StepNo}: replacement changed={changed}, genPhaseScript length={genPhaseScript.Length}, replacedScript length={replacedScript.Length}");
                        if (changed)
                        {
                            // Find and log the diff context
                            foreach (var v in allVariables.Where(v => !string.IsNullOrEmpty(v.ResolvedValue)))
                            {
                                string coreVal = v.ResolvedValue.Trim('\'', '"');
                                if (!string.IsNullOrEmpty(coreVal) && replacedScript.Contains(coreVal))
                                {
                                    int idx = replacedScript.IndexOf(coreVal);
                                    int start = Math.Max(0, idx - 30);
                                    int len = Math.Min(coreVal.Length + 60, replacedScript.Length - start);
                                    LogHelper.Info($"[LockVarReplace] Found ResolvedValue core=[{coreVal}] in replacedScript at idx={idx}: ...{replacedScript.Substring(start, len)}...");
                                }
                            }
                        }

                        lockEntity.TestScript = SecurityHelper.Base64Encoded(replacedScript);
                        await _lockTestCaseQueryBLL.SaveForm(lockEntity);
                        LogHelper.Info($"[LockVarReplace] Updated TestScript for lock step Id={lockEntity.Id}");

                        if (!string.IsNullOrEmpty(runGuid))
                        {
                            await WriteReplacementTraceToRunResultAsync(lockEntity, replacedScript, runGuid);
                        }
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Error($"[LockVarReplace] Failed to update TestScript for lock step Id={lockEntity.Id}: {ex.Message}", ex);
                    }
                }

                LogHelper.Info($"[LockVarReplace] Completed variable replacement for TestCaseId={testCaseId}");
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[LockVarReplace] Failed to replace variables in lock scripts: TestCaseId={testCaseId}", ex);
            }
        }

        private async Task WriteReplacementTraceToRunResultAsync(
            LockTestCaseQueryEntity lockEntity, string replacedScript, string runGuid)
        {
            try
            {
                var runResultBLL = new TestCaseRunResultBLL();
                var runResultList = await runResultBLL.GetList(new TestCaseRunResultListParam { RunGuid = runGuid });
                var matchedResult = runResultList?.Data?
                    .FirstOrDefault(r => r.TestSteps == lockEntity.TestSteps
                        || r.Id == lockEntity.Id);

                if (matchedResult != null)
                {
                    matchedResult.TestScript = SecurityHelper.Base64Encoded(replacedScript);
                    await runResultBLL.SaveForm(matchedResult);
                    LogHelper.Info($"[LockVarReplace] Trace written to RunResult Id={matchedResult.Id} for lock step");
                }
                else
                {
                    LogHelper.Info($"[LockVarReplace] No matching RunResult found for lock step Id={lockEntity.Id}, trace skipped");
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[LockVarReplace] Failed to write replacement trace to RunResult: {ex.Message}", ex);
            }
        }

        public async Task<ValidationResult> ValidateReplacedVariablesAsync(long testCaseId, long suiteId)
        {
            try
            {
                LogHelper.Info($"[LockVarReplace] Validating replaced lock scripts: TestCaseId={testCaseId}, SuiteId={suiteId}");

                var lockResult = await _lockTestCaseQueryBLL.GetList(new LockTestCaseQueryListParam { TestCaseId = testCaseId, SuiteId = suiteId });

                if (lockResult.Data == null || !lockResult.Data.Any())
                {
                    return ValidationResult.Success();
                }

                var unresolvedPattern = new Regex(@"\{[A-Za-z_][A-Za-z0-9_]*\}", RegexOptions.Compiled);

                var allVariables = await _testCaseVariableService.GetByTestCaseId(testCaseId, suiteId);
                var userVarNames = new HashSet<string>(
                    (allVariables ?? new List<TestCaseVariableEntity>())
                        .Where(v => !string.IsNullOrEmpty(v.UserVarName))
                        .Select(v => v.UserVarName),
                    StringComparer.OrdinalIgnoreCase);

                var warnings = new List<string>();

                foreach (var lockEntity in lockResult.Data)
                {
                    if (string.IsNullOrEmpty(lockEntity.TestScript))
                    {
                        continue;
                    }

                    try
                    {
                        string testScript = SecurityHelper.Base64Decoded(lockEntity.TestScript);
                        if (string.IsNullOrEmpty(testScript))
                        {
                            continue;
                        }

                        var matches = unresolvedPattern.Matches(testScript);
                        foreach (Match match in matches)
                        {
                            var placeholder = match.Value;
                            var innerName = placeholder.TrimStart('{').TrimEnd('}');
                            if (userVarNames.Contains(innerName) || _builtinManager.IsBuiltinVariable(innerName))
                            {
                                var warnMsg = $"Lock step Id={lockEntity.Id}, TestSteps=\"{lockEntity.TestSteps}\": unresolved variable placeholder {placeholder}";
                                warnings.Add(warnMsg);
                                LogHelper.Warn($"[LockVarReplace] Validation: {warnMsg}");
                            }
                        }
                    }
                    catch (Exception decodeEx)
                    {
                        LogHelper.Error($"[LockVarReplace] Validation: failed to decode TestScript for lock step Id={lockEntity.Id}: {decodeEx.Message}");
                    }
                }

                if (warnings.Any())
                {
                    var errorMessage = $"Lock script validation failed: {warnings.Count} unresolved placeholder(s). "
                        + string.Join("; ", warnings.Take(5))
                        + (warnings.Count > 5 ? $" and {warnings.Count - 5} more" : "");
                    return ValidationResult.Failure(errorMessage);
                }

                LogHelper.Info($"[LockVarReplace] Validation passed: all {lockResult.Data.Count} lock scripts resolved");
                return ValidationResult.Success();
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[LockVarReplace] Validation error: TestCaseId={testCaseId}: {ex.Message}", ex);
                return ValidationResult.Failure($"Lock script validation error: {ex.Message}");
            }
        }
    }
}
