using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Newtonsoft.Json;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    public class PreprocessException : Exception
    {
        public PreprocessException(string message) : base(message) { }
    }

    public class PreprocessResult
    {
        public Dictionary<string, string> ResolvedValueMap { get; set; } = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        public HashSet<string> CaseOwnedVariables { get; set; } = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        public bool Success { get; set; }
        public string ErrorMessage { get; set; }
        public List<UnresolvedVariable> UnresolvedVariables { get; set; } = new List<UnresolvedVariable>();
        public bool HasCircularDependency { get; set; }
        public string CyclePath { get; set; }

        public static PreprocessResult Ok(Dictionary<string, string> resolvedValueMap, bool success = true)
        {
            return new PreprocessResult
            {
                ResolvedValueMap = resolvedValueMap,
                Success = success
            };
        }

        public static PreprocessResult Fail(string errorMessage)
        {
            return new PreprocessResult
            {
                Success = false,
                ErrorMessage = errorMessage
            };
        }

        public static PreprocessResult Circular(string cyclePath)
        {
            return new PreprocessResult
            {
                Success = false,
                HasCircularDependency = true,
                CyclePath = cyclePath,
                ErrorMessage = $"Circular dependency detected: {cyclePath}"
            };
        }
    }

    public class UnresolvedVariable
    {
        public long TestCaseId { get; set; }
        public string UserVarName { get; set; }
        public string RequiredVarName { get; set; }
        public string Reason { get; set; }
    }

    public class PreprocessService
    {
        private const int MAX_RESOLVED_VALUE_LENGTH = 10000;

        private readonly TestCaseVariableService _variableService;
        private readonly DependencyResolverService _depResolver;
        private readonly PreprocessScopeResolver _scopeResolver;
        private readonly ExecutionTraceBLL _traceBLL;
        private readonly DebugInfoBLL _debugInfoBLL;
        private readonly BuiltinVariableManager _builtinManager;
        private readonly TestCaseVariableBLL _testCaseVariableBLL;
        private readonly SuiteBLL _suiteBLL;

        public PreprocessService(
            TestCaseVariableService variableService,
            DependencyResolverService depResolver,
            PreprocessScopeResolver scopeResolver,
            ExecutionTraceBLL traceBLL,
            DebugInfoBLL debugInfoBLL,
            BuiltinVariableManager builtinManager,
            TestCaseVariableBLL testCaseVariableBLL,
            SuiteBLL suiteBLL)
        {
            _variableService = variableService ?? throw new ArgumentNullException(nameof(variableService));
            _depResolver = depResolver ?? throw new ArgumentNullException(nameof(depResolver));
            _scopeResolver = scopeResolver ?? throw new ArgumentNullException(nameof(scopeResolver));
            _traceBLL = traceBLL ?? throw new ArgumentNullException(nameof(traceBLL));
            _debugInfoBLL = debugInfoBLL ?? throw new ArgumentNullException(nameof(debugInfoBLL));
            _builtinManager = builtinManager ?? throw new ArgumentNullException(nameof(builtinManager));
            _testCaseVariableBLL = testCaseVariableBLL ?? throw new ArgumentNullException(nameof(testCaseVariableBLL));
            _suiteBLL = suiteBLL ?? throw new ArgumentNullException(nameof(suiteBLL));
        }

        public async Task<PreprocessResult> PreprocessAsync(
            long testCaseId, long suiteId, string runBatchGuid)
        {
            if (!IsEnabled())
            {
                return PreprocessResult.Ok(new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase));
            }

            if (suiteId <= 0)
            {
                LogHelper.Warn($"[Preprocess] Invalid SuiteId={suiteId}, skipping preprocessing. TestCaseId={testCaseId}");
                return PreprocessResult.Ok(new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase));
            }

            // 修复：移除 fast-path 守卫，与 BatchPreprocessAsync 保持一致。
            // 凡是 scope 内含 out 变量的，都应该走 ResolvePreprocessScopeAsync 生成新 ResolvedValue。
            // 旧逻辑 GetByTestCaseId(testCaseId, suiteId) 在变量契约 SuiteId 不匹配时会误判 "No variables found"，
            // 导致 out 变量的 ResolvedValue 不更新（jb0013 问题根因）。
            var startTime = DateTime.Now;

            await WriteTraceAsync(runBatchGuid, suiteId, testCaseId, "preprocess_start", "Running", startTime, null,
                JsonConvert.SerializeObject(new { testCaseId, suiteId, runBatchGuid }), null, null);

            try
            {
                _depResolver.ClearCache(suiteId);

                var scopeResult = await _scopeResolver.ResolvePreprocessScopeAsync(new List<long> { testCaseId }, suiteId);
                var expandedIds = scopeResult.ResolvedScope;

                if (scopeResult.AddedByCascade > 0)
                {
                    LogHelper.Info($"[Preprocess] Scope expanded: 1 �?{expandedIds.Count} " +
                                   $"(+{scopeResult.AddedByCascade} by cascade). RunBatchGuid={runBatchGuid}");
                }

                var allVariables = scopeResult.AllVariables;
                var variablesByCase = allVariables
                    .GroupBy(v => v.TestCaseId)
                    .ToDictionary(g => g.Key, g => g.ToList());

                var depResult = await _depResolver.ResolveDependencies(suiteId);
                IEnumerable<long> orderedIds;
                if (depResult.ExecutionOrder == null || !depResult.ExecutionOrder.Any())
                {
                    orderedIds = expandedIds;
                    LogHelper.Warn($"[BatchPreprocess] No dependency order available, using expandedIds: [{string.Join(",", expandedIds)}]. RunBatchGuid={runBatchGuid}");
                }
                else
                {
                    var depOrdered = depResult.ExecutionOrder.Where(id => expandedIds.Contains(id)).ToList();
                    var remaining = expandedIds.Where(id => !depOrdered.Contains(id)).ToList();
                    orderedIds = depOrdered.Concat(remaining);
                    LogHelper.Info($"[BatchPreprocess] Execution order: [{string.Join(",", orderedIds)}] (depOrdered=[{string.Join(",", depOrdered)}], remaining=[{string.Join(",", remaining)}]). RunBatchGuid={runBatchGuid}");
                }

                PreprocessResult result = null;
                var sharedMap = new ConcurrentDictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                var globalOutVarOwners = new ConcurrentDictionary<string, long>(StringComparer.OrdinalIgnoreCase);

                foreach (var caseId in orderedIds)
                {
                    if (!variablesByCase.TryGetValue(caseId, out var caseContracts) || !caseContracts.Any())
                    {
                        continue;
                    }

                    // P1-Fix: Provider cases (added by cascade, NOT the target case being run)
                    // must be treated as READ-ONLY. Their Out variable ResolvedValue must NOT be
                    // regenerated here, otherwise {timestamp} etc. would change across runs.
                    // Only read the provider's existing ResolvedValue into sharedMap so the
                    // target case's In variables can reference it.
                    if (caseId != testCaseId)
                    {
                        foreach (var c in caseContracts)
                        {
                            if (c.ContractType == VariableContractTypeEnum.Out
                                && !string.IsNullOrEmpty(c.UserVarName)
                                && !string.IsNullOrEmpty(c.ResolvedValue))
                            {
                                sharedMap[c.UserVarName] = c.ResolvedValue;
                                globalOutVarOwners.TryAdd(c.UserVarName, caseId);
                                LogHelper.Info($"[Preprocess] Read-only reuse provider Case {caseId} Out variable '{c.UserVarName}' " +
                                               $"ResolvedValue='{c.ResolvedValue}' (no regeneration). RunBatchGuid={runBatchGuid}");
                            }
                            else if (c.ContractType == VariableContractTypeEnum.Out
                                     && !string.IsNullOrEmpty(c.UserVarName)
                                     && string.IsNullOrEmpty(c.ResolvedValue))
                            {
                                LogHelper.Warn($"[Preprocess] Provider Case {caseId} Out variable '{c.UserVarName}' has empty ResolvedValue. " +
                                               $"Provider case must be run first to generate Out variable value. RunBatchGuid={runBatchGuid}");
                            }
                        }
                        await WriteTraceAsync(runBatchGuid, suiteId, caseId, "preprocess_cascade_complete", "Success",
                            null, null, null,
                            JsonConvert.SerializeObject(sharedMap.Where(kv => caseContracts.Any(c => c.UserVarName == kv.Key)).ToDictionary(kv => kv.Key, kv => kv.Value)),
                            null);
                        continue;
                    }

                    var caseResult = await ProcessContractsAsync(caseContracts, suiteId, runBatchGuid, sharedMap, globalOutVarOwners);
                    if (caseId == testCaseId)
                    {
                        result = caseResult;
                    }
                }

                if (result == null)
                {
                    var contracts = await _variableService.GetByTestCaseId(testCaseId, suiteId);
                    result = await ProcessContractsAsync(contracts ?? new List<TestCaseVariableEntity>(), suiteId, runBatchGuid, sharedMap, globalOutVarOwners);
                }

                var status = result.Success ? "Success" : "Failed";
                await WriteTraceAsync(runBatchGuid, suiteId, testCaseId, "preprocess_complete", status,
                    startTime, DateTime.Now,
                    null,
                    JsonConvert.SerializeObject(result.ResolvedValueMap),
                    result.ErrorMessage);

                return result;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"PreprocessAsync failed: TestCaseId={testCaseId}, SuiteId={suiteId}, RunBatchGuid={runBatchGuid}", ex);
                await WriteTraceAsync(runBatchGuid, suiteId, testCaseId, "preprocess_complete", "Failed",
                    startTime, DateTime.Now, null, null, ex.Message);
                return PreprocessResult.Fail(ex.Message);
            }
        }

        public async Task<Dictionary<long, PreprocessResult>> BatchPreprocessAsync(
            List<long> testCaseIds, long suiteId, string runBatchGuid)
        {
            if (!IsEnabled())
            {
                return testCaseIds.ToDictionary(
                    id => id,
                    _ => PreprocessResult.Ok(new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)));
            }

            if (suiteId <= 0)
            {
                LogHelper.Warn($"[BatchPreprocess] Invalid SuiteId={suiteId}, skipping preprocessing.");
                return testCaseIds.ToDictionary(
                    id => id,
                    _ => PreprocessResult.Ok(new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)));
            }

            var startTime = DateTime.Now;
            var results = new Dictionary<long, PreprocessResult>();

            await WriteTraceAsync(runBatchGuid, suiteId, 0, "preprocess_start", "Running", startTime, null,
                JsonConvert.SerializeObject(new { testCaseIds, suiteId, runBatchGuid }), null, null);

            try
            {
                _depResolver.ClearCache(suiteId);

                var scopeResult = await _scopeResolver.ResolvePreprocessScopeAsync(testCaseIds, suiteId);
                var expandedIds = scopeResult.ResolvedScope;

                if (scopeResult.AddedByCascade > 0)
                {
                    LogHelper.Info($"[BatchPreprocess] Scope expanded: {testCaseIds.Count} �?{expandedIds.Count} " +
                                   $"(+{scopeResult.AddedByCascade} by cascade). RunBatchGuid={runBatchGuid}");
                }

                var allVariables = scopeResult.AllVariables;
                var variablesByCase = allVariables
                    .GroupBy(v => v.TestCaseId)
                    .ToDictionary(g => g.Key, g => g.ToList());

                var depResult = await _depResolver.ResolveDependencies(suiteId);
                IEnumerable<long> orderedIds;
                if (depResult.ExecutionOrder == null || !depResult.ExecutionOrder.Any())
                {
                    orderedIds = expandedIds;
                    LogHelper.Warn($"[BatchPreprocess] No dependency order available, using expandedIds: [{string.Join(",", expandedIds)}]. RunBatchGuid={runBatchGuid}");
                }
                else
                {
                    var depOrdered = depResult.ExecutionOrder.Where(id => expandedIds.Contains(id)).ToList();
                    var remaining = expandedIds.Where(id => !depOrdered.Contains(id)).ToList();
                    orderedIds = depOrdered.Concat(remaining);
                    LogHelper.Info($"[BatchPreprocess] Execution order: [{string.Join(",", orderedIds)}] (depOrdered=[{string.Join(",", depOrdered)}], remaining=[{string.Join(",", remaining)}]). RunBatchGuid={runBatchGuid}");
                }

                var sharedMap = new ConcurrentDictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                var globalOutVarOwners = new ConcurrentDictionary<string, long>(StringComparer.OrdinalIgnoreCase);

                var targetCaseIdSet = new HashSet<long>(testCaseIds);

                foreach (var testCaseId in orderedIds)
                {
                    if (!variablesByCase.TryGetValue(testCaseId, out var contracts) || !contracts.Any())
                    {
                        results[testCaseId] = PreprocessResult.Ok(new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase));
                        continue;
                    }

                    // P1-Fix: Provider cases (added by cascade, NOT in the original target set)
                    // must be treated as READ-ONLY. Their Out variable ResolvedValue must NOT be
                    // regenerated here, otherwise {timestamp} etc. would change across runs.
                    // The Out variable is only regenerated when its defining case runs its own
                    // preprocess phase (i.e., when the user explicitly runs the provider case).
                    // Here we only read the provider's existing ResolvedValue into sharedMap so
                    // downstream In variables can reference it.
                    if (!targetCaseIdSet.Contains(testCaseId))
                    {
                        foreach (var c in contracts)
                        {
                            if (c.ContractType == VariableContractTypeEnum.Out
                                && !string.IsNullOrEmpty(c.UserVarName)
                                && !string.IsNullOrEmpty(c.ResolvedValue))
                            {
                                sharedMap[c.UserVarName] = c.ResolvedValue;
                                globalOutVarOwners.TryAdd(c.UserVarName, testCaseId);
                                LogHelper.Info($"[BatchPreprocess] Read-only reuse provider Case {testCaseId} Out variable '{c.UserVarName}' " +
                                               $"ResolvedValue='{c.ResolvedValue}' (no regeneration). RunBatchGuid={runBatchGuid}");
                            }
                        }
                        results[testCaseId] = PreprocessResult.Ok(new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase));
                        await WriteTraceAsync(runBatchGuid, suiteId, testCaseId, "preprocess_cascade_complete", "Success",
                            null, null, null,
                            JsonConvert.SerializeObject(results[testCaseId].ResolvedValueMap),
                            null);
                        continue;
                    }

                    var caseResult = await ProcessContractsAsync(contracts, suiteId, runBatchGuid, sharedMap, globalOutVarOwners);
                    results[testCaseId] = caseResult;

                    if (!targetCaseIdSet.Contains(testCaseId))
                    {
                        var cascadeStatus = caseResult.Success ? "Success" : "Failed";
                        await WriteTraceAsync(runBatchGuid, suiteId, testCaseId, "preprocess_cascade_complete", cascadeStatus,
                            null, null, null,
                            JsonConvert.SerializeObject(caseResult.ResolvedValueMap),
                            caseResult.ErrorMessage);
                    }
                }

                var allSuccess = results.All(r => r.Value.Success);
                var status = allSuccess ? "Success" : "PartialFailure";
                await WriteTraceAsync(runBatchGuid, suiteId, 0, "preprocess_complete", status,
                    startTime, DateTime.Now,
                    JsonConvert.SerializeObject(testCaseIds),
                    JsonConvert.SerializeObject(results.Where(r => testCaseIds.Contains(r.Key)).ToDictionary(r => r.Key, r => r.Value.Success)),
                    allSuccess ? null : "Some cases failed preprocessing");

                var filteredResults = results
                    .Where(r => testCaseIds.Contains(r.Key))
                    .ToDictionary(r => r.Key, r => r.Value);
                return filteredResults;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"BatchPreprocessAsync failed: SuiteId={suiteId}, RunBatchGuid={runBatchGuid}", ex);
                await WriteTraceAsync(runBatchGuid, suiteId, 0, "preprocess_complete", "Failed",
                    startTime, DateTime.Now, null, null, ex.Message);
                foreach (var testCaseId in testCaseIds)
                {
                    if (!results.ContainsKey(testCaseId))
                    {
                        results[testCaseId] = PreprocessResult.Fail(ex.Message);
                    }
                }
                return results;
            }
        }

        private async Task<PreprocessResult> ProcessContractsAsync(
            List<TestCaseVariableEntity> contracts, long suiteId, string runBatchGuid,
            ConcurrentDictionary<string, string> sharedMap,
            ConcurrentDictionary<string, long> globalOutVarOwners = null,
            ConcurrentDictionary<long, byte> cascadeTracker = null)
        {
            if (cascadeTracker == null)
            {
                cascadeTracker = new ConcurrentDictionary<long, byte>();
            }

            var sorted = contracts
                .OrderBy(c => c.step_no ?? 0)
                .ThenBy(c => c.ContractType == VariableContractTypeEnum.Out ? 0 : 1)
                .ToList();

            var unresolvedVars = new List<UnresolvedVariable>();
            var pendingUpdates = new List<TestCaseVariableEntity>();

            var outVariables = sorted.Where(c => c.ContractType == VariableContractTypeEnum.Out).ToList();
            foreach (var contract in outVariables)
            {
                string resolvedValue = await ResolveOutVariableAsync(contract, suiteId, runBatchGuid, sharedMap);
                resolvedValue = TruncateIfNeeded(resolvedValue, contract.UserVarName, contract.TestCaseId, runBatchGuid);
                contract.ResolvedValue = resolvedValue;
                contract.LastRunBatchGuid = runBatchGuid;
                pendingUpdates.Add(contract);

                if (!string.IsNullOrEmpty(contract.UserVarName))
                {
                    if (globalOutVarOwners != null)
                    {
                        if (globalOutVarOwners.TryGetValue(contract.UserVarName, out var existingCaseId) && existingCaseId != contract.TestCaseId)
                        {
                            LogHelper.Warn($"Duplicate Out variable '{contract.UserVarName}' detected across cases: " +
                                           $"Case {existingCaseId} and Case {contract.TestCaseId}. " +
                                           $"Last writer wins. RunBatchGuid={runBatchGuid}");
                        }
                        globalOutVarOwners[contract.UserVarName] = contract.TestCaseId;
                    }

                    sharedMap[contract.UserVarName] = resolvedValue;
                }
            }

            var resolveOutTime = DateTime.Now;
            await WriteTraceAsync(runBatchGuid, suiteId, contracts.FirstOrDefault()?.TestCaseId ?? 0,
                "preprocess_out_resolve", "Success", resolveOutTime, resolveOutTime,
                JsonConvert.SerializeObject(outVariables.Select(v => v.UserVarName).ToList()),
                JsonConvert.SerializeObject(sharedMap), null);

            var inVariables = sorted.Where(c => c.ContractType == VariableContractTypeEnum.In).ToList();
            foreach (var contract in inVariables)
            {
                try
                {
                    string resolvedValue = await ResolveInVariableAsync(contract, suiteId, runBatchGuid, sharedMap, cascadeTracker);
                    resolvedValue = TruncateIfNeeded(resolvedValue, contract.UserVarName, contract.TestCaseId, runBatchGuid);
                    contract.ResolvedValue = resolvedValue;
                    contract.LastRunBatchGuid = runBatchGuid;
                    sharedMap[contract.UserVarName] = resolvedValue;
                    pendingUpdates.Add(contract);
                }
                catch (PreprocessException ex)
                {
                    var matches = Regex.Matches(contract.OriginalValue ?? "", @"\{([^}]+)\}");
                    foreach (Match match in matches)
                    {
                        string varName = match.Groups[1].Value;
                        if (!sharedMap.ContainsKey(varName) && !_builtinManager.IsBuiltinVariable(varName))
                        {
                            unresolvedVars.Add(new UnresolvedVariable
                            {
                                TestCaseId = contract.TestCaseId,
                                UserVarName = contract.UserVarName,
                                RequiredVarName = varName,
                                Reason = ex.Message
                            });
                        }
                    }

                    contract.ResolvedValue = contract.OriginalValue;
                    contract.LastRunBatchGuid = runBatchGuid;
                    pendingUpdates.Add(contract);

                    LogHelper.Warn($"In variable resolution partial failure: TestCaseId={contract.TestCaseId}, UserVarName={contract.UserVarName}, Error={ex.Message}");
                }
            }

            bool batchUpdateFailed = false;
            int conflictCount = 0;
            foreach (var contract in pendingUpdates)
            {
                if (!contract.Id.HasValue || contract.Id.Value <= 0)
                    continue;
                try
                {
                    var saved = await _variableService.SaveResolvedValueAtomic(
                        contract.Id.Value, contract.ResolvedValue,
                        contract.ResolvedValueVersion, source: 1, contract.LastRunBatchGuid);
                    if (!saved)
                    {
                        conflictCount++;
                        LogHelper.Warn($"ResolvedValue write conflict: VariableId={contract.Id.Value}, " +
                            $"SuiteId={suiteId}, RunBatchGuid={runBatchGuid}, " +
                            $"ExpectedVersion={contract.ResolvedValueVersion}, skipped");
                    }
                }
                catch (Exception ex)
                {
                    batchUpdateFailed = true;
                    LogHelper.Error($"SaveResolvedValueAtomic failed: VariableId={contract.Id.Value}, RunBatchGuid={runBatchGuid}", ex);
                }
            }
            if (conflictCount > 0)
            {
                LogHelper.Warn($"[ProcessContractsAsync] {conflictCount} write conflicts in Preprocess phase, SuiteId={suiteId}, RunBatchGuid={runBatchGuid}");
            }

            var resolveInTime = DateTime.Now;
            await WriteTraceAsync(runBatchGuid, suiteId, contracts.FirstOrDefault()?.TestCaseId ?? 0,
                "preprocess_in_resolve", batchUpdateFailed ? "BatchUpdateFailed" : (unresolvedVars.Any() ? "PartialFailure" : "Success"), resolveInTime, resolveInTime,
                JsonConvert.SerializeObject(inVariables.Select(v => v.UserVarName).ToList()),
                JsonConvert.SerializeObject(sharedMap),
                batchUpdateFailed ? "Batch update ResolvedValue to DB failed" : (unresolvedVars.Any() ? $"Unresolved variables: {string.Join(", ", unresolvedVars.Select(v => v.RequiredVarName))}" : null));

            if (unresolvedVars.Any())
            {
                await SaveUnresolvedDebugInfoAsync(suiteId, unresolvedVars, runBatchGuid);
            }

            var caseOwnedVars = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var c in contracts)
            {
                if (!string.IsNullOrEmpty(c.UserVarName))
                {
                    caseOwnedVars.Add(c.UserVarName);
                }
            }

            return new PreprocessResult
            {
                ResolvedValueMap = sharedMap.ToDictionary(kvp => kvp.Key, kvp => kvp.Value, StringComparer.OrdinalIgnoreCase),
                CaseOwnedVariables = caseOwnedVars,
                Success = !unresolvedVars.Any() && !batchUpdateFailed,
                UnresolvedVariables = unresolvedVars,
                ErrorMessage = batchUpdateFailed ? "Batch update ResolvedValue to DB failed" : (unresolvedVars.Any() ? $"Unresolved variables: {string.Join(", ", unresolvedVars.Select(v => v.RequiredVarName))}" : null)
            };
        }

        private async Task<string> ResolveOutVariableAsync(
            TestCaseVariableEntity contract, long suiteId, string runBatchGuid,
            ConcurrentDictionary<string, string> resolvedValueMap)
        {
            /* 规则（用户明确）：Out 变量每次预处理时必须重新生成 ResolvedValue。
             * - {timestamp} 等内置变量每次 run 生成新值（BuiltinVariableManager.SetSuiteContext 已清缓存）
             * - 嵌套引用其他变量时通过 resolvedValueMap 拿当前 run batch 的最新值
             * - 即使 DB 里已有 ResolvedValue（来自上次 run），本次 run 也要覆盖
             * 历史背景：曾因"已有 ResolvedValue 直接复用"导致跨 run timestamp 不变，
             *          jb0013 这种 Out 变量（'HQ Job'-{timestamp}）一直返回旧值。
             * In 变量侧不受影响：In 通过 resolvedValueMap 或跨 case cascade 拿本次 run 的 Out 值。 */
            string value = contract.OriginalValue ?? string.Empty;
            if (string.IsNullOrEmpty(value))
            {
                return string.Empty;
            }

            /* Design contract: step placeholder {{X}} is stored verbatim in OriginalValue.
             * Outer {{}} marks the variable boundary; inner X may contain builtin placeholders
             * like {random}, {timestamp} or user variable references like {user_var}.
             * ResolveBuiltinVariables/EscapeDoubleBraces protects {{X}} as a sentinel token,
             * which prevents the inner {X} from being matched by PlaceholderRegex.
             * Strip one brace layer {{X}} -> {X} so the existing {X} pipeline can resolve it.
             * Idempotent for already-single-braced values like {AutoJob-{random}} (DB norm). */
            if (value.StartsWith("{{") && value.EndsWith("}}") && value.Length > 4)
            {
                string inner = value.Substring(2, value.Length - 4);
                if (!inner.Contains("{{") && !inner.Contains("}}"))
                {
                    value = "{" + inner + "}";
                }
            }

            value = VariablePlaceholderConstants.EscapeDoubleBraces(value);

            if (contract.ContainsBuiltin || _builtinManager.DetectBuiltinVariables(value).Any())
            {
                _builtinManager.SetSuiteContext(suiteId);
                try
                {
                    value = _builtinManager.ReplaceBuiltinVariables(value);
                }
                finally
                {
                    _builtinManager.ClearSuiteContext();
                }
            }

            var matches = Regex.Matches(value, @"\{([^}]+)\}");
            for (int i = matches.Count - 1; i >= 0; i--)
            {
                var match = matches[i];
                string varName = match.Groups[1].Value;
                if (resolvedValueMap.TryGetValue(varName, out string resolvedValue))
                {
                    value = value.Remove(match.Index, match.Length).Insert(match.Index, resolvedValue);
                }
            }

            value = VariablePlaceholderConstants.UnescapeDoubleBraces(value);

            if (value.StartsWith("{") && value.EndsWith("}") && value.Length > 1)
            {
                string inner = value.Substring(1, value.Length - 2);
                if (!inner.Contains("{") && !inner.Contains("}"))
                {
                    value = inner;
                }
            }

            LogHelper.Info($"Out variable resolved: UserVarName={contract.UserVarName}, " +
                           $"OriginalValue={contract.OriginalValue}, ResolvedValue={value}, RunBatchGuid={runBatchGuid}");
            return value;
        }

        private async Task<string> ResolveInVariableAsync(
            TestCaseVariableEntity contract, long suiteId, string runBatchGuid,
            ConcurrentDictionary<string, string> resolvedValueMap,
            ConcurrentDictionary<long, byte> cascadeTracker)
        {
            if (!string.IsNullOrEmpty(contract.UserVarName) &&
                resolvedValueMap.TryGetValue(contract.UserVarName, out string resolvedValue))
            {
                LogHelper.Info($"In variable resolved: UserVarName={contract.UserVarName}, ResolvedValue={resolvedValue}, RunBatchGuid={runBatchGuid}");
                return resolvedValue;
            }

            var cascadeResult = await TryCascadeResolveAsync(contract, suiteId, runBatchGuid, resolvedValueMap, cascadeTracker);
            if (cascadeResult != null)
            {
                return cascadeResult;
            }

            throw new PreprocessException(
                $"In variable '{contract.UserVarName}' (TestCaseId={contract.TestCaseId}) cannot find corresponding Out variable in Suite {suiteId}. " +
                $"Ensure an Out variable with the same UserVarName exists and is processed before this In variable.");
        }

        private async Task<string> TryCascadeResolveAsync(
            TestCaseVariableEntity contract, long suiteId, string runBatchGuid,
            ConcurrentDictionary<string, string> resolvedValueMap,
            ConcurrentDictionary<long, byte> cascadeTracker)
        {
            if (string.IsNullOrEmpty(contract.UserVarName))
            {
                return null;
            }

            var suiteEntity = await _suiteBLL.GetEntity(suiteId);
            if (suiteEntity?.Data == null || string.IsNullOrEmpty(suiteEntity.Data.TestCaseIds))
            {
                LogHelper.Warn($"[TryCascadeResolve] Suite {suiteId} has no TestCaseIds.");
                return null;
            }

            var allCaseIds = suiteEntity.Data.TestCaseIds
                .Split(',', StringSplitOptions.RemoveEmptyEntries)
                .Select(s => long.TryParse(s.Trim(), out var id) ? id : 0)
                .Where(id => id > 0 && id != contract.TestCaseId)
                .Distinct()
                .ToList();

            if (!allCaseIds.Any())
            {
                return null;
            }

            var manager = new TestCaseVariableManager();

            foreach (var providerCaseId in allCaseIds)
            {
                if (cascadeTracker.ContainsKey(providerCaseId))
                {
                    continue;
                }

                try
                {
                    var steps = await _testCaseVariableBLL.DecodeStepsFromDbAsync(providerCaseId);
                    if (steps == null || !steps.Any())
                    {
                        continue;
                    }

                    bool stepsNeedSave = false;
                    var autoContracts = manager.AutoGenerateVariableContracts(steps, ref stepsNeedSave, suiteId);
                    if (autoContracts?.Variables == null || !autoContracts.Variables.Any())
                    {
                        continue;
                    }

                    var providerOutVars = autoContracts.Variables
                        .Where(v => string.Equals(v.ContractType, "Out", StringComparison.OrdinalIgnoreCase)
                                 && !string.IsNullOrEmpty(v.UserVarName))
                        .ToList();

                    var matchedVar = providerOutVars.FirstOrDefault(v =>
                        string.Equals(v.UserVarName, contract.UserVarName, StringComparison.OrdinalIgnoreCase));

                    if (matchedVar == null)
                    {
                        continue;
                    }

                    LogHelper.Info($"[TryCascadeResolve] Case {providerCaseId} provides Out variable '{contract.UserVarName}', reading existing ResolvedValue (read-only, no cascade regeneration). RunBatchGuid={runBatchGuid}");

                    cascadeTracker.TryAdd(providerCaseId, 0);

                    // Read-only reuse: provider case's Out variable ResolvedValue must NOT be
                    // regenerated here. Calling ProcessContractsAsync would re-resolve {timestamp}
                    // etc., mutating the Out variable's value across runs. The Out variable is
                    // only regenerated when its defining case runs its own preprocess phase.
                    var providerContracts = await _variableService.GetByTestCaseId(providerCaseId, suiteId);
                    if (providerContracts == null || !providerContracts.Any())
                    {
                        continue;
                    }

                    var providerOutVar = providerContracts.FirstOrDefault(v =>
                        v.ContractType == VariableContractTypeEnum.Out
                        && string.Equals(v.UserVarName, contract.UserVarName, StringComparison.OrdinalIgnoreCase));

                    if (providerOutVar == null)
                    {
                        continue;
                    }

                    if (!string.IsNullOrEmpty(providerOutVar.ResolvedValue))
                    {
                        LogHelper.Info($"[TryCascadeResolve] Read-only reuse Out variable '{contract.UserVarName}' " +
                                       $"ResolvedValue='{providerOutVar.ResolvedValue}' from Case {providerCaseId}. RunBatchGuid={runBatchGuid}");
                        return providerOutVar.ResolvedValue;
                    }

                    // ResolvedValue is empty → provider case has not run its preprocess yet.
                    // Do NOT force regeneration here; let the caller report unresolved.
                    LogHelper.Warn($"[TryCascadeResolve] Provider Case {providerCaseId} has Out variable '{contract.UserVarName}' but ResolvedValue is empty (provider not yet preprocessed). RunBatchGuid={runBatchGuid}");
                    continue;
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[TryCascadeResolve] Failed to cascade resolve from Case {providerCaseId}: {ex.Message}");
                }
            }

            return null;
        }

        private static string ExtractFallbackValue(string originalValue)
        {
            string value = (originalValue ?? string.Empty).Trim();
            if (string.IsNullOrEmpty(value))
            {
                return string.Empty;
            }

            if (value.StartsWith("{") && value.EndsWith("}") && value.Length > 1)
            {
                value = value.Substring(1, value.Length - 2);
            }

            if (value.StartsWith("'") && value.EndsWith("'") && value.Length > 1)
            {
                value = value.Substring(1, value.Length - 2);
            }

            return value;
        }

        private async Task SaveUnresolvedDebugInfoAsync(
            long suiteId, List<UnresolvedVariable> unresolvedVars, string runBatchGuid)
        {
            try
            {
                var entries = unresolvedVars.Select(v => new DebugInfoEntry
                {
                    TestCaseId = v.TestCaseId,
                    Category = "Execution",
                    Message = $"Variable '{{{v.RequiredVarName}}}' is not resolved",
                    Detail = v.Reason,
                    Suggestion = $"Ensure the Out variable '{v.RequiredVarName}' is provided by another test case in the same suite, " +
                                 "or define it as a global variable."
                }).ToList();

                await _debugInfoBLL.SaveDebugInfoAsync(suiteId, entries, runBatchGuid);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"Failed to save unresolved variable debug info: SuiteId={suiteId}", ex);
            }
        }

        private async Task WriteTraceAsync(
            string runBatchGuid, long suiteId, long testCaseId,
            string phase, string status,
            DateTime? startTime, DateTime? endTime,
            string inputSnapshot, string outputSnapshot, string errorMessage)
        {
            try
            {
                await _traceBLL.WriteTraceAsync(
                    runBatchGuid, suiteId, testCaseId, phase, status,
                    startTime, endTime, inputSnapshot, outputSnapshot, errorMessage);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"Failed to write execution trace: Phase={phase}, RunBatchGuid={runBatchGuid}", ex);
            }
        }

        private string TruncateIfNeeded(string value, string varName, long testCaseId, string runBatchGuid)
        {
            if (string.IsNullOrEmpty(value) || value.Length <= MAX_RESOLVED_VALUE_LENGTH)
            {
                return value;
            }
            LogHelper.Warn($"[Preprocess] ResolvedValue truncated: VarName={varName}, TestCaseId={testCaseId}, " +
                           $"OriginalLength={value.Length}, TruncatedTo={MAX_RESOLVED_VALUE_LENGTH}. RunBatchGuid={runBatchGuid}");
            return value.Substring(0, MAX_RESOLVED_VALUE_LENGTH);
        }

        private bool IsEnabled()
        {
            return true;
        }
    }
}
