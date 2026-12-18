using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.Cli;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.Cli;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    public class CliRunBLL
    {
        private readonly BatchRunService _batchRunService = new();
        private readonly BatchRunRelationShipService _batchRunRelationShipService = new();
        private readonly TestCaseService _testCaseService = new();
        private readonly TestCaseRunHistoryEntityService _runHistoryService = new();
        private readonly EnvironmentService _environmentService = new();
        private readonly ProjectService _projectService = new();
        private readonly SuiteService _suiteService = new();
        private readonly TestCaseEnqueueService _enqueueService;
        private readonly PreprocessService _preprocessService;
        private readonly TestCaseCurrentRunningBLL _testCaseCurrentRunningBLL = new();

        public CliRunBLL(TestCaseEnqueueService enqueueService, PreprocessService preprocessService)
        {
            _enqueueService = enqueueService ?? throw new ArgumentNullException(nameof(enqueueService));
            _preprocessService = preprocessService ?? throw new ArgumentNullException(nameof(preprocessService));
        }

        public async Task<TData<CliTriggerRunResponse>> TriggerBatchRunAsync(CliTriggerRunRequest request)
        {
            var result = new TData<CliTriggerRunResponse>();
            try
            {
                var testCases = await ResolveTestCasesAsync(request);
                if (testCases == null || !testCases.Any())
                {
                    result.Tag = 0;
                    result.Message = "No test cases found for the given criteria";
                    return result;
                }

                var envId = request.EnvironmentId;
                var testCaseIds = testCases.Select(tc => tc.Id ?? 0).Where(id => id > 0).ToList();

                // P6.2 (autojob-and-queue-redesign/spec.md v1.1.3):
                // Removed blanket IsAnyCurrentlyRunning rejection — it rejected the ENTIRE
                // batch even when only 1 case was Running. Now per-case handling decides:
                //   - Manual trigger (ForceExecution=true): Running guard cascade-cleans each
                //     stale Running row → NoStart (audit: [ForceExecution(batch-cascade)])
                //   - Auto trigger (ForceExecution=false): Running guard rejects ONLY the
                //     Running cases (reported in rejectedDetails), other cases enqueue normally
                //
                // BatchRunPreCleanAsync logs a summary of detected Running cases for audit
                // visibility before the enqueue loop begins.
                bool isManualTrigger = string.Equals(request.TriggerType, "manual", StringComparison.OrdinalIgnoreCase);
                await BatchRunPreCleanAsync(testCaseIds, envId, request.SuiteId ?? 0, isManualTrigger);

                var batchRunEntity = new BatchRunEntity
                {
                    ProjectId = request.ProjectId,
                    EnvironmentId = request.EnvironmentId,
                    RunStatus = TestCaseRunStatus.NoStart,
                    CallbackUrl = request.CallbackUrl,
                    CiContextJson = SerializeCiContext(request.CiContext),
                    ParallelRuntimeEnvironment = 1,
                    RetentionTime = 7,
                    TestingPhase = 0
                };
                
                try
                {
                    await _batchRunService.SaveForm(batchRunEntity);
                }
                catch (Exception saveEx)
                {
                    LogHelper.Error($"[CliRunBLL] Failed to save BatchRunEntity. ProjectId={request.ProjectId}, EnvironmentId={request.EnvironmentId}, Error: {saveEx.Message}", saveEx);
                    throw;
                }

                if (request.SuiteId.HasValue && request.SuiteId.Value > 0)
                {
                    batchRunEntity.SelectedTestCaseIds = string.Join(",", testCases.Where(tc => tc.Id.HasValue).Select(tc => tc.Id.Value));
                    await _batchRunService.SaveForm(batchRunEntity);
                }

                var modules = testCases.Select(tc => tc.Module ?? "Uncategorized").Distinct().ToList();
                foreach (var module in modules)
                {
                    var relation = new BatchRunRelationShipEntity
                    {
                        BatchRunId = batchRunEntity.Id.Value,
                        Module = module,
                    };
                    await _batchRunRelationShipService.SaveForm(relation);
                }

                var rejectedDetails = new List<RejectedDetail>();
                int queuedCount = 0;
                /* Spec: MCPPlaywright-RunGuid-Stability-Spec.md (P0 — G4 dead code removal)
                 * 原 cliRunGuid 同时被用作：(1) BatchPreprocess 的 runBatchGuid（有用）；(2) EnqueueTestCaseRequest.RunGuid（死代码，EnqueueTestCaseAsync 不读）。
                 * 删除 (2) 的传播，保留 (1) 的 runBatchGuid 生成。重命名以澄清语义。 */
                string runBatchGuid = null;
                var suiteId = request.SuiteId ?? 0;

                if (suiteId > 0)
                {
                    runBatchGuid = Guid.NewGuid().ToString();
                        try
                        {
                            var batchResult = await _preprocessService.BatchPreprocessAsync(testCaseIds, suiteId, runBatchGuid);
                            if (!batchResult.Values.All(r => r.Success))
                            {
                                var failedCount = batchResult.Values.Count(r => !r.Success);
                                LogHelper.Warn($"[CliRun] BatchPreprocess partially failed: {failedCount}/{batchResult.Values.Count} cases");
                            }
                        }
                        catch (Exception ex)
                        {
                            LogHelper.Warn($"[CliRun] BatchPreprocess exception: {ex.Message}");
                        }
                }

                // P-Fix-DeferredBlock (2026-08-17): For manual triggers, force-clean any prior
                // Running/Deferred/NoStart state left by a previous batch run (e.g. cases that
                // failed PreFlight due to MCP being down). Without ForceExecution+CleanCurrentRunning,
                // CheckActiveRunAsync rejects them as "currently running" and the new batch only
                // enqueues a handful of cases. This is safe because manual triggers are explicit
                // user actions — we always want a clean slate.
                //
                // NOTE: Do NOT set CleanLockRecords=true here — that would flip IsLockQuery=false
                // on the RunHistory, which then makes ResolveTestCasesAsync filter the case out
                // on the next trigger (it only picks up cases with IsLockQuery=true). ForceExecution
                // + CleanCurrentRunning alone are enough to bypass the "currently running" check.
                // (isManualTrigger declared above, before BatchRunPreCleanAsync)

                foreach (var tc in testCases)
                {
                    var enqueueResult = await _enqueueService.EnqueueTestCaseAsync(new EnqueueTestCaseRequest
                    {
                        TestCaseId = tc.Id.Value,
                        EnvironmentId = request.EnvironmentId,
                        SuiteId = request.SuiteId ?? 0,
                        ScreenName = ScreenNameEnum.Batch,
                        AllowNoStartUpdate = true,
                        ResetRunTimes = true,
                        ForceExecution = isManualTrigger,
                        CleanCurrentRunning = isManualTrigger,
                        /* P0-G4: 已删除 RunGuid = runBatchGuid 传播（EnqueueTestCaseAsync 不读 request.RunGuid，是死代码） */
                    });

                    if (enqueueResult.Tag == 1)
                    {
                        queuedCount++;
                    }
                    else
                    {
                        rejectedDetails.Add(new RejectedDetail
                        {
                            TestCaseId = tc.Id.ToString(),
                            TestName = tc.TestName,
                            Reason = enqueueResult.Message
                        });
                    }
                }

                result.Data = new CliTriggerRunResponse
                {
                    BatchRunId = batchRunEntity.Id.ToString(),
                    TotalCases = testCases.Count,
                    QueuedCases = queuedCount,
                    RejectedCases = rejectedDetails.Count,
                    RejectedDetails = rejectedDetails
                };
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                result.Description = ex.InnerException?.Message ?? "No inner exception";
                result.DebugInfo = ex.StackTrace?.Substring(0, Math.Min(1000, ex.StackTrace.Length)) ?? "No stack trace";
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// P6.2 (autojob-and-queue-redesign/spec.md v1.1.3):
        /// Pre-clean audit pass — detects Running RunHistory rows for the given
        /// testCaseIds + environmentId and logs a summary before the enqueue loop.
        ///
        /// This does NOT itself reset the rows — the actual cleanup happens per-case
        /// in the enqueue loop via ForceExecution=true (manual trigger) which
        /// triggers UpdateExistingRunHistoryAsync's Running guard cascade-clean.
        ///
        /// For auto triggers (ForceExecution=false), Running cases are left intact
        /// and will be reported in rejectedDetails by the enqueue loop.
        ///
        /// Audit log format:
        ///   [BatchRunPreClean] Detected N Running cases (manual=true): TestCaseId=..., TestCaseId=...
        ///   [BatchRunPreClean] Manual trigger — will cascade-clean via ForceExecution in enqueue loop
        ///   [BatchRunPreClean] Auto trigger — Running cases will be rejected per-case
        /// </summary>
        private async Task BatchRunPreCleanAsync(
            List<long> testCaseIds,
            long environmentId,
            long suiteId,
            bool isManualTrigger)
        {
            if (testCaseIds == null || testCaseIds.Count == 0)
                return;

            try
            {
                // Query Running RunHistory rows for these test cases
                var runHistories = await _runHistoryService.GetListByTestCaseIds(testCaseIds, environmentId);
                var runningCases = runHistories?
                    .Where(r => r.RunStatus == TestCaseRunStatus.Running)
                    .ToList() ?? new List<TestCaseRunHistoryEntity>();

                if (runningCases.Count == 0)
                {
                    LogHelper.Info($"[BatchRunPreClean] No Running cases detected for {testCaseIds.Count} testCases, envId={environmentId}, suiteId={suiteId}");
                    return;
                }

                var runningIds = string.Join(", ", runningCases.Select(r => $"TestCaseId={r.TestCaseId}"));
                LogHelper.Warn($"[BatchRunPreClean] Detected {runningCases.Count} Running case(s) " +
                               $"(manual={isManualTrigger}, envId={environmentId}, suiteId={suiteId}): {runningIds}");

                if (isManualTrigger)
                {
                    LogHelper.Warn($"[BatchRunPreClean] Manual trigger — will cascade-clean {runningCases.Count} Running case(s) via ForceExecution in enqueue loop");
                }
                else
                {
                    LogHelper.Warn($"[BatchRunPreClean] Auto trigger — {runningCases.Count} Running case(s) will be rejected per-case in rejectedDetails");
                }
            }
            catch (Exception ex)
            {
                // Pre-clean is advisory only — must NOT block the batch run
                LogHelper.Error($"[BatchRunPreClean] Audit query failed (non-blocking): {ex.Message}", ex);
            }
        }

        public async Task<TData<CliBatchStatusModel>> GetBatchRunStatusAsync(long batchRunId)
        {
            var result = new TData<CliBatchStatusModel>();
            try
            {
                var batchRun = await _batchRunService.GetEntity(batchRunId);
                if (batchRun == null)
                {
                    result.Tag = 0;
                    result.Message = "BatchRun not found";
                    return result;
                }

                var modules = await GetModulesForBatchRunAsync(batchRunId);
                var filteredTestCases = await GetTestCasesByModulesAsync(batchRun.ProjectId, modules);
                var testCaseIds = filteredTestCases.Where(tc => tc.Id.HasValue).Select(tc => tc.Id.Value).Distinct().ToList();

                var runHistories = new List<TestCaseRunHistoryEntity>();
                if (testCaseIds.Any())
                {
                    runHistories = await _runHistoryService.GetListByTestCaseIds(testCaseIds, batchRun.EnvironmentId);
                }

                var lockedHistories = runHistories.Where(h => h.IsLockQuery).ToList();

                int totalCases = lockedHistories.Count;
                int finishedCases = lockedHistories.Count(h => h.RunStatus == TestCaseRunStatus.Finished);
                int passedCases = lockedHistories.Count(h => h.RunResult == TestCaseRunResult.Success);
                int failedCases = lockedHistories.Count(h => h.RunResult == TestCaseRunResult.Failure);
                int queuedCases = lockedHistories.Count(h => h.RunStatus == TestCaseRunStatus.NoStart);
                int runningCases = lockedHistories.Count(h => h.RunStatus == TestCaseRunStatus.Running);
                int cancelledCases = lockedHistories.Count(h => h.RunResult == TestCaseRunResult.Cancelled);

                string status = "Queued";
                if (runningCases > 0) status = "Running";
                if (totalCases > 0 && finishedCases + cancelledCases == totalCases) status = "Finished";
                if (cancelledCases == totalCases && totalCases > 0) status = "Cancelled";

                DateTime? startTime = lockedHistories
                    .Where(h => h.StartRunTime.HasValue)
                    .Select(h => h.StartRunTime.Value)
                    .Cast<DateTime?>()
                    .Min();

                int elapsedSeconds = 0;
                if (startTime.HasValue)
                {
                    var endTime = lockedHistories
                        .Where(h => h.EndRunTime.HasValue)
                        .Select(h => h.EndRunTime.Value)
                        .Cast<DateTime?>()
                        .Max() ?? DateTime.Now;
                    elapsedSeconds = (int)(endTime - startTime.Value).TotalSeconds;
                }

                var moduleStatuses = new List<ModuleStatus>();
                foreach (var module in modules)
                {
                    var moduleTestCaseIds = filteredTestCases
                        .Where(tc => (tc.Module ?? "Uncategorized") == module && tc.Id.HasValue)
                        .Select(tc => tc.Id.Value)
                        .ToHashSet();

                    var moduleHistories = lockedHistories.Where(h => moduleTestCaseIds.Contains(h.TestCaseId)).ToList();

                    moduleStatuses.Add(new ModuleStatus
                    {
                        Module = module,
                        Total = moduleHistories.Count,
                        Passed = moduleHistories.Count(h => h.RunResult == TestCaseRunResult.Success),
                        Failed = moduleHistories.Count(h => h.RunResult == TestCaseRunResult.Failure),
                        Pending = moduleHistories.Count(h => h.RunStatus != TestCaseRunStatus.Finished)
                    });
                }

                result.Data = new CliBatchStatusModel
                {
                    BatchRunId = batchRunId.ToString(),
                    Status = status,
                    TotalCases = totalCases,
                    FinishedCases = finishedCases,
                    PassedCases = passedCases,
                    FailedCases = failedCases,
                    QueuedCases = queuedCases,
                    RunningCases = runningCases,
                    CancelledCases = cancelledCases,
                    StartTime = startTime,
                    ElapsedSeconds = elapsedSeconds,
                    Modules = moduleStatuses,
                    WebUrl = WebUrlHelper.GenerateBatchRunUrl(GetWebUiBaseUrl(), batchRun.ProjectId, batchRunId),
                    ProjectId = batchRun.ProjectId
                };
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        public async Task<TData<CliBatchResultModel>> GetBatchRunResultsAsync(long batchRunId, string token = null)
        {
            var result = new TData<CliBatchResultModel>();
            try
            {
                var batchRun = await _batchRunService.GetEntity(batchRunId);
                if (batchRun == null)
                {
                    result.Tag = 0;
                    result.Message = "BatchRun not found";
                    return result;
                }

                var modules = await GetModulesForBatchRunAsync(batchRunId);
                var filteredTestCases = await GetTestCasesByModulesAsync(batchRun.ProjectId, modules);
                var testCaseIds = filteredTestCases.Where(tc => tc.Id.HasValue).Select(tc => tc.Id.Value).Distinct().ToList();

                var runHistories = new List<TestCaseRunHistoryEntity>();
                if (testCaseIds.Any())
                {
                    runHistories = await _runHistoryService.GetListByTestCaseIds(testCaseIds, batchRun.EnvironmentId);
                }

                var lockedHistories = runHistories.Where(h => h.IsLockQuery).ToList();
                var testCaseMap = filteredTestCases
                    .Where(tc => tc.Id.HasValue)
                    .ToDictionary(tc => tc.Id.Value, tc => tc);
                
                var ciContext = GetCiContextFromBatchRun(batchRun);
                var webUiBaseUrl = GetWebUiBaseUrl();

                var caseResults = new List<CaseResult>();
                foreach (var history in lockedHistories)
                {
                    testCaseMap.TryGetValue(history.TestCaseId, out var tc);

                    int durationSeconds = 0;
                    if (history.StartRunTime.HasValue && history.EndRunTime.HasValue)
                    {
                        durationSeconds = (int)(history.EndRunTime.Value - history.StartRunTime.Value).TotalSeconds;
                    }

                    var suiteId = history.SuiteId > 0 ? history.SuiteId : 0;
                    if (suiteId == 0)
                    {
                        suiteId = await GetSuiteIdByTestCaseIdAsync(history.TestCaseId, batchRun.ProjectId);
                    }
                    var detailUrl = WebUrlHelper.GenerateTestCaseDetailUrl(webUiBaseUrl, history.TestCaseId, suiteId, token);
                    
                    caseResults.Add(new CaseResult
                    {
                        TestCaseId = history.TestCaseId.ToString(),
                        TestId = history.TestId ?? tc?.TestId,
                        TestName = history.TestName ?? tc?.TestName,
                        Module = history.Module ?? tc?.Module ?? "Uncategorized",
                        RunResult = history.RunResult.ToString(),
                        StartRunTime = history.StartRunTime,
                        EndRunTime = history.EndRunTime,
                        DurationSeconds = durationSeconds,
                        IssueSummary = history.IssueSummary,
                        SuiteId = suiteId > 0 ? suiteId.ToString() : null,
                        WebUrl = detailUrl,
                        CommitSha = ciContext?.CommitSha,
                        Branch = ciContext?.Branch,
                        Token = token
                    });
                }

                int total = caseResults.Count;
                int passed = caseResults.Count(c => c.RunResult == TestCaseRunResult.Success.ToString());
                int failed = caseResults.Count(c => c.RunResult == TestCaseRunResult.Failure.ToString());

                string status = "Queued";
                if (caseResults.Any(c => c.EndRunTime.HasValue))
                {
                    var pending = caseResults.Count(c => !c.EndRunTime.HasValue);
                    if (pending == 0) status = "Finished";
                    else status = "Running";
                }

                result.Data = new CliBatchResultModel
                {
                    BatchRunId = batchRunId.ToString(),
                    Status = status,
                    Summary = new ResultSummary
                    {
                        Total = total,
                        Passed = passed,
                        Failed = failed
                    },
                    Cases = caseResults,
                    WebUrl = WebUrlHelper.GenerateBatchRunUrl(webUiBaseUrl, batchRun.ProjectId, batchRunId),
                    ProjectId = batchRun.ProjectId
                };
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        public async Task<TData<int>> CancelBatchRunAsync(long batchRunId)
        {
            var result = new TData<int>();
            try
            {
                var batchRun = await _batchRunService.GetEntity(batchRunId);
                if (batchRun == null)
                {
                    result.Tag = 0;
                    result.Message = "BatchRun not found";
                    return result;
                }

                var modules = await GetModulesForBatchRunAsync(batchRunId);
                var filteredTestCases = await GetTestCasesByModulesAsync(batchRun.ProjectId, modules);
                var testCaseIds = filteredTestCases.Where(tc => tc.Id.HasValue).Select(tc => tc.Id.Value).Distinct().ToList();

                var runHistories = new List<TestCaseRunHistoryEntity>();
                if (testCaseIds.Any())
                {
                    runHistories = await _runHistoryService.GetListByTestCaseIds(testCaseIds, batchRun.EnvironmentId);
                }

                var cancellableHistories = runHistories
                    .Where(h => h.IsLockQuery && (h.RunStatus == TestCaseRunStatus.NoStart || h.RunStatus == TestCaseRunStatus.Running))
                    .ToList();

                int cancelledCount = 0;
                foreach (var history in cancellableHistories)
                {
                    history.RunStatus = TestCaseRunStatus.Finished;
                    history.RunResult = TestCaseRunResult.Cancelled;
                    history.EndRunTime = DateTime.Now;
                    await _runHistoryService.SaveForm(history);
                    cancelledCount++;
                }

                result.Data = cancelledCount;
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        public async Task<TData<List<CliModuleModel>>> GetModulesAsync(long projectId)
        {
            var result = new TData<List<CliModuleModel>>();
            try
            {
                var testCases = await _testCaseService.GetList(new TestCaseListParam { ProjectId = projectId.ToString() });
                var allRunHistories = await _runHistoryService.GetList(new TestCaseRunHistoryParam { ProjectId = projectId.ToString() });
                var lockedTestCaseIds = new HashSet<long>(
                    allRunHistories
                    .Where(h => h.IsLockQuery && h.TestCaseId > 0)
                    .Select(h => h.TestCaseId)
                    .Distinct()
                );

                var moduleModels = testCases
                    .GroupBy(tc => tc.Module ?? "Uncategorized")
                    .Select(g => new CliModuleModel
                    {
                        Module = g.Key,
                        LockedCaseCount = g.Count(tc => tc.Id.HasValue && lockedTestCaseIds.Contains(tc.Id.Value)),
                        TotalCaseCount = g.Count()
                    })
                    .ToList();

                result.Data = moduleModels;
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        public async Task<TData<List<CliEnvironmentModel>>> GetEnvironmentsAsync(long projectId)
        {
            var result = new TData<List<CliEnvironmentModel>>();
            try
            {
                var environments = await _environmentService.GetList(new EnvironmentListParam { ProjectId = projectId.ToString() });

                result.Data = environments.Select(e => new CliEnvironmentModel
                {
                    Id = e.Id ?? 0,
                    EnvironmentName = e.EnvironmentName,
                    IsDefault = e.IsDefault,
                    TargetServerURL = e.TargetServerURL
                }).ToList();
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        public async Task<TData<List<CliSuiteModel>>> GetSuitesAsync(long projectId)
        {
            var result = new TData<List<CliSuiteModel>>();
            try
            {
                var suites = await _suiteService.GetList(new SuiteListParam { ProjectId = projectId.ToString() });

                result.Data = suites.Select(s => new CliSuiteModel
                {
                    Id = s.Id ?? 0,
                    Name = s.Name,
                    TestCaseCount = string.IsNullOrEmpty(s.TestCaseIds) ? 0 : s.TestCaseIds.Split(',', StringSplitOptions.RemoveEmptyEntries).Length,
                    TestPhase = s.TestPhase
                }).ToList();
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        public async Task<TData<List<CliProjectModel>>> GetProjectsAsync()
        {
            var result = new TData<List<CliProjectModel>>();
            try
            {
                var projects = await _projectService.GetList(new ProjectListParam());

                result.Data = projects.Select(p => new CliProjectModel
                {
                    Id = p.Id ?? 0,
                    Name = p.Name,
                    Description = p.Description
                }).ToList();
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        private async Task<List<string>> GetModulesForBatchRunAsync(long batchRunId)
        {
            var relations = await _batchRunRelationShipService.GetList(new BatchRunRelationShipListParam { BatchRunId = batchRunId });
            return relations.Select(r => r.Module ?? "Uncategorized").Distinct().ToList();
        }

        private async Task<List<TestCaseEntity>> GetTestCasesByModulesAsync(long projectId, List<string> modules)
        {
            var allRunHistories = await _runHistoryService.GetList(new TestCaseRunHistoryParam { ProjectId = projectId.ToString() });
            var lockedTestCaseIds = new HashSet<long>(
                allRunHistories
                .Where(h => h.IsLockQuery && h.TestCaseId > 0)
                .Select(h => h.TestCaseId)
                .Distinct()
            );

            var allTestCases = await _testCaseService.GetList(new TestCaseListParam { ProjectId = projectId.ToString() });
            
            var query = allTestCases.Where(tc => tc.Id.HasValue && lockedTestCaseIds.Contains(tc.Id.Value));
            
            if (modules != null && modules.Any())
            {
                query = query.Where(tc => modules.Contains(tc.Module ?? "Uncategorized"));
            }
            
            return query.ToList();
        }

        private async Task<List<TestCaseEntity>> ResolveTestCasesAsync(CliTriggerRunRequest request)
        {
            var allRunHistories = await _runHistoryService.GetList(new TestCaseRunHistoryParam { ProjectId = request.ProjectId.ToString() });
            var lockedTestCaseIds = new HashSet<long>(
                allRunHistories
                .Where(h => h.IsLockQuery && h.TestCaseId > 0)
                .Select(h => h.TestCaseId)
                .Distinct()
            );

            if (request.SuiteId.HasValue && request.SuiteId.Value > 0)
            {
                var suite = await _suiteService.GetEntity(request.SuiteId.Value);
                if (suite == null || string.IsNullOrEmpty(suite.TestCaseIds))
                    return new List<TestCaseEntity>();

                var ids = suite.TestCaseIds.Split(',', StringSplitOptions.RemoveEmptyEntries)
                    .Select(s => s.Trim().ParseToLong())
                    .Where(id => id > 0 && lockedTestCaseIds.Contains(id))
                    .ToList();

                if (!ids.Any()) return new List<TestCaseEntity>();

                var allTestCases = await _testCaseService.GetList(new TestCaseListParam { ProjectId = request.ProjectId.ToString() });
                return allTestCases
                    .Where(tc => tc.Id.HasValue && ids.Contains(tc.Id.Value))
                    .ToList();
            }

            if (!string.IsNullOrEmpty(request.TestCaseIds))
            {
                var ids = request.TestCaseIds.Split(',', StringSplitOptions.RemoveEmptyEntries)
                    .Select(s => s.Trim().ParseToLong())
                    .Where(id => id > 0 && lockedTestCaseIds.Contains(id))
                    .ToList();

                if (!ids.Any()) return new List<TestCaseEntity>();

                var allTestCases = await _testCaseService.GetList(new TestCaseListParam { ProjectId = request.ProjectId.ToString() });
                return allTestCases
                    .Where(tc => tc.Id.HasValue && ids.Contains(tc.Id.Value))
                    .ToList();
            }

            if (!string.IsNullOrEmpty(request.Modules) || (!request.SuiteId.HasValue && string.IsNullOrEmpty(request.TestCaseIds)))
            {
                var moduleList = string.IsNullOrEmpty(request.Modules)
                    ? new List<string>()
                    : request.Modules.Split(',', StringSplitOptions.RemoveEmptyEntries)
                        .Select(m => m.Trim().Trim('"', '\'').Trim())
                        .Where(m => !string.IsNullOrEmpty(m))
                        .ToList();

                var allTestCases = await _testCaseService.GetList(new TestCaseListParam { ProjectId = request.ProjectId.ToString() });

                IQueryable<TestCaseEntity> query = allTestCases.AsQueryable();

                query = query.Where(tc => tc.Id.HasValue && lockedTestCaseIds.Contains(tc.Id.Value));

                if (moduleList.Any())
                {
                    query = query.Where(tc => moduleList.Contains(tc.Module ?? "Uncategorized"));
                }

                var result = query.ToList();

                if (!result.Any())
                {
                    var lockedModules = allTestCases
                        .Where(tc => tc.Id.HasValue && lockedTestCaseIds.Contains(tc.Id.Value))
                        .Select(tc => tc.Module ?? "Uncategorized")
                        .Distinct()
                        .ToList();
                    LogHelper.Warn($"[CliRunBLL] No test cases found. ProjectId={request.ProjectId}, Modules=[{request.Modules}], " +
                        $"LockedTestCaseCount={lockedTestCaseIds.Count}, LockedModules=[{string.Join(", ", lockedModules)}], " +
                        $"TotalProjectCases={allTestCases.Count}, RunHistoryCount={allRunHistories.Count}");
                }

                return result;
            }

            return new List<TestCaseEntity>();
        }
        
        private string SerializeCiContext(CiRunContext ciContext)
        {
            if (ciContext == null)
                return null;
            
            try
            {
                return Newtonsoft.Json.JsonConvert.SerializeObject(ciContext);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[CliRunBLL] Failed to serialize CiContext: {ex.Message}");
                return null;
            }
        }
        
        private CiRunContext DeserializeCiContext(string json)
        {
            if (string.IsNullOrEmpty(json))
                return null;
            
            try
            {
                return Newtonsoft.Json.JsonConvert.DeserializeObject<CiRunContext>(json);
            }
            catch
            {
                return null;
            }
        }
        
        private string GetWebUiBaseUrl()
        {
            try
            {
                var configUrl = GlobalContext.Configuration?["WebUiBaseUrl"];
                if (!string.IsNullOrEmpty(configUrl))
                {
                    // 如果配置URL包含路径段（如 /site/ 或 /batch/），提取基础URL
                    if (configUrl.Contains("/site/") || configUrl.Contains("/batch/"))
                    {
                        // 提取基础域名部分
                        var uri = new Uri(configUrl);
                        return $"{uri.Scheme}://{uri.Host}:{uri.Port}";
                    }
                    return configUrl.TrimEnd('/');
                }
                // 配置缺失时给出明确告警并返回 null，让上层决定是否继续
                LogHelper.Warn("[CliRunBLL] WebUiBaseUrl 未在 appsettings.json 中配置，链接生成将跳过");
                return null;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[CliRunBLL] WebUiBaseUrl 配置读取失败: {ex.Message}，链接生成将跳过");
                return null;
            }
        }
        
        private CiRunContext GetCiContextFromBatchRun(BatchRunEntity batchRun)
        {
            return DeserializeCiContext(batchRun?.CiContextJson);
        }

        private async Task<long> GetSuiteIdByTestCaseIdAsync(long testCaseId, long projectId)
        {
            try
            {
                var suites = await _suiteService.GetList(new SuiteListParam { ProjectId = projectId.ToString() });
                foreach (var suite in suites)
                {
                    if (!string.IsNullOrEmpty(suite.TestCaseIds))
                    {
                        var caseIds = suite.TestCaseIds.Split(',', StringSplitOptions.RemoveEmptyEntries)
                            .Select(id => id.Trim().ParseToLong())
                            .ToList();
                        if (caseIds.Contains(testCaseId))
                        {
                            return suite.Id ?? 0;
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[CliRunBLL] Failed to get SuiteId for TestCaseId={testCaseId}: {ex.Message}");
            }
            return 0;
        }
    }
}
