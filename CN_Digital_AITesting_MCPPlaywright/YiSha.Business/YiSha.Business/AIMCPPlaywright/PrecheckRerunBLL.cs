using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// P1-Task9 (harness-runtime-executability-precheck): BLL for the closed-loop
    /// precheck re-run. Re-runs the runtime executability precheck against cases
    /// with PrecheckResult in (failed, not_run) for a given project, without
    /// requiring a full batch run.
    ///
    /// Flow:
    ///   1. Resolve project slug from projectId (ProjectEntity.Name + NormalizeProjectName).
    ///   2. Query DB for cases with PrecheckResult = "failed" (optionally "not_run").
    ///   2b. P-App-Case-Skip: split out App cases (TestPlatformHelper.ResolveFromEntity
    ///       > 0, i.e. TSC platform=app/ios or StartUrl "app://"). The Python precheck
    ///       (runtime_executability_precheck) is a Playwright Web-only check with no
    ///       notion of App cases, so an App verdict from it would be meaningless and
    ///       could pollute the DB. App cases are therefore reported as "skipped" with
    ///       reason "app_case_not_supported_by_web_precheck" and their DB
    ///       PrecheckResult is left untouched; only Web cases continue below.
    ///   3. Write cases to a temp JSON file (case_name, start_url, decoded steps).
    ///   4. Invoke Python precheck via Process.Start ("python -m ... --project ... --input ...").
    ///   5. Parse stdout JSON summary + read precheck_results.json for per-case details.
    ///   6. Update DB: PrecheckResult, PrecheckFailedStep, PrecheckFailedReason.
    ///   7. Auto-unblock: if a case flipped failed → passed AND RunStatus == Blocked,
    ///      reset RunStatus to NoStart (spec "Open Questions" point 1, default = auto-unblock).
    ///   8. Return RerunPrecheckResponse with summary + per-case results.
    ///
    /// Testability: the 4 external dependencies (project name resolution, DB query,
    /// Python invocation, DB update) are virtual methods. Tests subclass and override
    /// these to inject mock data without hitting the real DB or launching Python.
    /// See RerunPrecheckFailedTests.cs.
    /// </summary>
    public class PrecheckRerunBLL
    {
        private readonly ProjectBLL _projectBLL;
        private readonly TestCaseService _testCaseService;

        /// <summary>
        /// Path to the Python executable. Defaults to "python" (resolved via PATH).
        /// Can be overridden via the PYTHON_EXECUTABLE env var for deployments
        /// where Python is not on PATH.
        /// </summary>
        protected virtual string PythonExecutable =>
            Environment.GetEnvironmentVariable("PYTHON_EXECUTABLE") ?? "python";

        /// <summary>
        /// Working directory for the Python process. Must be the CMP repo's
        /// <c>scripts/</c> directory so that <c>python -m semantic_harness...</c>
        /// resolves (the <c>semantic_harness</c> package lives at
        /// <c>scripts/semantic_harness/</c>).
        /// Defaults to the relative path from the backend to the CMP scripts dir.
        /// Can be overridden via the HARNESS_SCRIPTS_DIR env var.
        /// </summary>
        protected virtual string PythonWorkingDirectory =>
            Environment.GetEnvironmentVariable("HARNESS_SCRIPTS_DIR")
            ?? Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..",
                "..", "..", "CN_Digital_AITesting_MCPPlaywrightCMP", "scripts"));

        /// <summary>
        /// Timeout for the Python precheck process. Default 10 minutes (the
        /// precheck can take 1-5 minutes depending on case count, per spec
        /// "Design Boundaries"). Can be overridden via env var.
        /// </summary>
        protected virtual TimeSpan ProcessTimeout =>
            TimeSpan.FromMinutes(int.Parse(Environment.GetEnvironmentVariable("PRECHECK_PROCESS_TIMEOUT_MIN") ?? "10"));

        public PrecheckRerunBLL() : this(null, null) { }

        public PrecheckRerunBLL(ProjectBLL projectBLL = null, TestCaseService testCaseService = null)
        {
            _projectBLL = projectBLL ?? new ProjectBLL();
            _testCaseService = testCaseService ?? new TestCaseService();
        }

        /// <summary>
        /// Main entry point: re-run the precheck for all failed (optionally not_run)
        /// cases in the given project. Returns a summary + per-case results.
        /// </summary>
        public virtual async Task<RerunPrecheckResponse> RerunPrecheckFailedAsync(
            long projectId, bool headed = false, bool includeNotRun = false)
        {
            var response = new RerunPrecheckResponse();

            // 1. Resolve project slug (e.g. "testing_coworker").
            string projectName = await ResolveProjectNameAsync(projectId);
            if (string.IsNullOrEmpty(projectName) || projectName == "unknown")
            {
                response.ErrorMessage = $"Cannot resolve project name for projectId={projectId}";
                return response;
            }

            // 2. Query cases to re-check.
            var cases = await QueryCasesToRecheckAsync(projectId, includeNotRun);
            if (cases == null || cases.Count == 0)
            {
                response.Total = 0;
                LogHelper.Info($"[PrecheckRerun] No cases to re-check for project={projectName} (projectId={projectId})");
                return response;
            }

            LogHelper.Info(
                $"[PrecheckRerun] Re-checking {cases.Count} case(s) for project={projectName} " +
                $"(headed={headed}, includeNotRun={includeNotRun})");

            // 2b. P-App-Case-Skip: split App cases from Web cases. The Python precheck
            // is Playwright Web-only — an App verdict from it would be meaningless, so
            // App cases are reported as skipped and their DB PrecheckResult is never
            // touched (recorded here, before the Python call, so a Python invocation
            // failure still reports them consistently).
            var appCases = new List<TestCaseEntity>();
            var webCases = new List<TestCaseEntity>();
            foreach (var tc in cases)
            {
                if (TestPlatformHelper.ResolveFromEntity(tc) > 0)
                {
                    appCases.Add(tc);
                }
                else
                {
                    webCases.Add(tc);
                }
            }
            if (appCases.Count > 0)
            {
                LogHelper.Info(
                    $"[PrecheckRerun] Skipping {appCases.Count} App case(s) for project={projectName} — " +
                    $"web-only precheck cannot judge them (reason=app_case_not_supported_by_web_precheck)");
                foreach (var tc in appCases)
                {
                    AddAppSkippedResult(response, tc);
                }
            }
            if (webCases.Count == 0)
            {
                // All cases are App — no Python invocation needed at all.
                response.Total = cases.Count;
                LogHelper.Info(
                    $"[PrecheckRerun] Complete (all App, no Python run): total={response.Total} " +
                    $"passed=0 failed=0 skipped={response.Skipped} unblocked=0");
                return response;
            }

            // 3. Write cases to temp JSON file (Web cases only — App cases must not
            // enter the Web-only precheck input).
            string inputJsonPath = await WriteCasesToTempJsonAsync(webCases, projectName);

            // 4. Invoke Python precheck.
            string stdout;
            try
            {
                stdout = await InvokePythonPrecheckAsync(projectName, inputJsonPath, headed);
            }
            catch (Exception ex)
            {
                response.ErrorMessage = $"Python precheck invocation failed: {ex.Message}";
                response.Total = cases.Count;
                response.Skipped = cases.Count;
                LogHelper.Error($"[PrecheckRerun] Python invocation failed: {ex.Message}");
                return response;
            }

            // 5. Parse stdout summary + read precheck_results.json.
            var precheckResults = ParsePrecheckOutput(stdout, projectName);

            // 6. Update DB + auto-unblock (Web cases only — App cases were already
            // reported as skipped in step 2b and must not get a Web verdict stamped).
            int unblocked = 0;
            foreach (var tc in webCases)
            {
                long testCaseId = tc.Id ?? 0;
                var match = precheckResults.Results.FirstOrDefault(
                    r => MatchCaseByName(r.CaseName, tc.TestName, testCaseId));
                if (match == null)
                {
                    // Case not found in precheck results — mark as skipped.
                    await UpdateCasePrecheckResultAsync(
                        testCaseId, "skipped", null, "case_not_found_in_precheck_results", false);
                    response.Results.Add(new RerunPrecheckCaseResult
                    {
                        TestCaseId = testCaseId,
                        TestName = tc.TestName,
                        PrecheckResult = "skipped",
                        PreviousResult = tc.PrecheckResult,
                        PrecheckFailedReason = "case_not_found_in_precheck_results",
                    });
                    response.Skipped++;
                    continue;
                }

                string newResult = match.PrecheckResult;
                int? failedStep = match.PrecheckFailedStep;
                string failedReason = match.PrecheckFailedReason;
                string previousResult = tc.PrecheckResult;

                // Auto-unblock candidate: failed → passed. Whether the case was
                // actually Blocked (RunStatus=6) is determined by the SQL UPDATE
                // below (WHERE RunStatus=6) — we count it as unblocked only when
                // the UPDATE actually flipped a row. This avoids reading RunStatus
                // as an enum (which would throw InvalidCastException via HackType).
                bool autoUnblockCandidate = previousResult == "failed" && newResult == "passed";

                // P5-UiDrift: stamp the drift annotation alongside the verdict
                // (null status keeps the existing DB value).
                string uiDriftStatus = NormalizeUiDriftStatus(match.UiDriftStatus);
                string uiDriftDetail = uiDriftStatus == null
                    ? null
                    : (match.UiDriftDetail ?? string.Empty);

                int rowsAffected = await UpdateCasePrecheckResultAsync(
                    testCaseId, newResult, failedStep, failedReason, autoUnblockCandidate,
                    uiDriftStatus, uiDriftDetail);
                bool wasUnblocked = autoUnblockCandidate && rowsAffected > 0;
                if (wasUnblocked) unblocked++;

                response.Results.Add(new RerunPrecheckCaseResult
                {
                    TestCaseId = testCaseId,
                    TestName = tc.TestName,
                    PrecheckResult = newResult,
                    PreviousResult = previousResult,
                    PrecheckFailedStep = failedStep,
                    PrecheckFailedReason = failedReason,
                    WasUnblocked = wasUnblocked,
                });

                switch (newResult)
                {
                    case "passed": response.Passed++; break;
                    case "failed": response.Failed++; break;
                    default: response.Skipped++; break;
                }
            }
            response.Total = cases.Count; // Web + App (App counted as skipped above)
            response.Unblocked = unblocked;

            LogHelper.Info(
                $"[PrecheckRerun] Complete: total={response.Total} passed={response.Passed} " +
                $"failed={response.Failed} skipped={response.Skipped} unblocked={response.Unblocked}");

            return response;
        }

        /// <summary>
        /// P-App-Case-Skip: record an App case as skipped in the response. Deliberately
        /// does NOT call UpdateCasePrecheckResultAsync — the Web-only precheck produced
        /// no verdict for this case, so stamping its DB PrecheckResult would pollute it
        /// with a meaningless (typically false-failed) value.
        /// </summary>
        private static void AddAppSkippedResult(RerunPrecheckResponse response, TestCaseEntity tc)
        {
            response.Results.Add(new RerunPrecheckCaseResult
            {
                TestCaseId = tc.Id ?? 0,
                TestName = tc.TestName,
                PrecheckResult = "skipped",
                PreviousResult = tc.PrecheckResult,
                PrecheckFailedReason = "app_case_not_supported_by_web_precheck",
                WasUnblocked = false,
            });
            response.Skipped++;
        }

        // ── Virtual helpers (overridable in tests) ────────────────────────────

        /// <summary>
        /// Get the count of cases with PrecheckResult = "failed" for a project.
        /// Used by the frontend to decide whether to show the "Re-run precheck" button.
        /// </summary>
        public virtual async Task<int> GetPrecheckFailedCountAsync(long projectId)
        {
            try
            {
                var parameters = new List<System.Data.Common.DbParameter>
                {
                    new Microsoft.Data.SqlClient.SqlParameter("@ProjectId", projectId),
                    new Microsoft.Data.SqlClient.SqlParameter("@Failed", "failed"),
                };
                string sql = @"SELECT COUNT(1) FROM [dbo].[TestCaseEntity]
                               WHERE ProjectId = @ProjectId AND PrecheckResult = @Failed";
                var result = await _testCaseService.BaseRepository().FindList<CountResult>(
                    sql, parameters.ToArray());
                return result?.FirstOrDefault()?.Count ?? 0;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[PrecheckRerun] GetPrecheckFailedCountAsync failed: {ex.Message}");
                return 0;
            }
        }

        private class CountResult
        {
            public int Count { get; set; }
        }

        /// <summary>
        /// Resolve the project slug (e.g. "testing_coworker") from a projectId.
        /// Queries ProjectEntity.Name and normalizes via the canonical simple
        /// rule ProjectService.NormalizeProjectName (lowercase + spaces→underscores),
        /// which matches the Python-side directory layout
        /// (semantic_harness/_00_config/projects/{slug}/config.yaml).
        ///
        /// NOTE: do NOT use CapabilityGapBLL.NormalizeProjectName here — that
        /// one applies the hybrid known-key rule ("Flow TMS-prod" → "flow"),
        /// which does NOT match the Python project config directory
        /// ("testing_coworker"). Using it causes ProjectConfig.load() to fail
        /// with "Project config not found", which makes login fail and every
        /// case fail the precheck.
        /// P-Fix-CopyDrift: was an inline copy of the slug rule; also fixed the
        /// stale doc above that still described the old first-word truncation.
        /// </summary>
        protected virtual async Task<string> ResolveProjectNameAsync(long projectId)
        {
            try
            {
                var result = await _projectBLL.GetEntity(projectId);
                if (result?.Data == null || string.IsNullOrEmpty(result.Data.Name))
                {
                    return "unknown";
                }
                // Canonical simple rule:
                //   "Testing Coworker" → "testing_coworker"
                //   "OneForma"         → "oneforma"
                // This matches the Python project config directory layout.
                return ProjectService.NormalizeProjectName(result.Data.Name);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[PrecheckRerun] ResolveProjectNameAsync failed for projectId={projectId}: {ex.Message}");
                return "unknown";
            }
        }

        /// <summary>
        /// Query DB for cases with PrecheckResult = "failed" (optionally "not_run").
        ///
        /// NOTE: we select only the columns BLL actually consumes (Id, TestName,
        /// StartUrl, Module, TestPhase, TestStepComplete, PrecheckResult,
        /// PrecheckFailedStep, PrecheckFailedReason). We deliberately AVOID reading
        /// RunResult / RunStatus columns because the repository's HackType uses
        /// Convert.ChangeType which does NOT support enum conversions — any enum
        /// column materialization throws "Invalid cast from 'System.Int32' to
        /// ...Enum". Auto-unblock logic now runs entirely in SQL (WHERE RunStatus=6)
        /// and returns @@ROWCOUNT, so the BLL never needs to read RunStatus.
        /// </summary>
        protected virtual async Task<List<TestCaseEntity>> QueryCasesToRecheckAsync(
            long projectId, bool includeNotRun)
        {
            const string selectColumns = @"
                SELECT Id, TestName, StartUrl, Module, TestPhase, TestStepComplete,
                       PrecheckResult, PrecheckFailedStep, PrecheckFailedReason";
            var parameters = new List<System.Data.Common.DbParameter>
            {
                new Microsoft.Data.SqlClient.SqlParameter("@ProjectId", projectId),
                new Microsoft.Data.SqlClient.SqlParameter("@Failed", "failed"),
            };
            string sql;
            if (includeNotRun)
            {
                sql = $@"{selectColumns}
                        FROM [dbo].[TestCaseEntity]
                        WHERE ProjectId = @ProjectId
                          AND (PrecheckResult = @Failed OR PrecheckResult = @NotRun)
                        ORDER BY Id";
                parameters.Add(new Microsoft.Data.SqlClient.SqlParameter("@NotRun", "not_run"));
            }
            else
            {
                sql = $@"{selectColumns}
                        FROM [dbo].[TestCaseEntity]
                        WHERE ProjectId = @ProjectId
                          AND PrecheckResult = @Failed
                        ORDER BY Id";
            }

            return (await _testCaseService.BaseRepository().FindList<TestCaseEntity>(sql, parameters.ToArray())).ToList();
        }

        /// <summary>
        /// Write the cases to a temp JSON file for the Python precheck to read.
        /// Returns the path to the temp file.
        /// </summary>
        protected virtual Task<string> WriteCasesToTempJsonAsync(
            List<TestCaseEntity> cases, string projectName)
        {
            var payload = new
            {
                project = projectName,
                cases = cases.Select(tc => new
                {
                    case_name = tc.TestName ?? $"TC-{tc.Id}",
                    case_id = tc.Id,
                    start_url = tc.StartUrl ?? "/home",
                    scenario_id = tc.Module ?? "",
                    page_name = tc.TestPhase ?? "",
                    steps = DecodeTestStepComplete(tc.TestStepComplete),
                }).ToList(),
            };

            string tempPath = Path.Combine(Path.GetTempPath(), $"precheck_input_{projectName}_{Guid.NewGuid():N}.json");
            // Use UTF-8 WITHOUT BOM: Python's json.load() rejects the BOM with
            // "Unexpected UTF-8 BOM (decode using utf-8-sig)". The default
            // Encoding.UTF8 emits a BOM (EF BB BF) at the start of the file,
            // which breaks the Python precheck process (exit code 1, no stderr
            // because the script catches the exception and prints to stdout).
            File.WriteAllText(tempPath, JsonConvert.SerializeObject(payload, Formatting.Indented), new System.Text.UTF8Encoding(false));
            LogHelper.Info($"[PrecheckRerun] Wrote {cases.Count} cases to {tempPath}");
            return Task.FromResult(tempPath);
        }

        /// <summary>
        /// Invoke the Python precheck via Process.Start. Returns stdout (a JSON
        /// summary string). Throws on process failure or non-zero exit code.
        /// </summary>
        protected virtual async Task<string> InvokePythonPrecheckAsync(
            string projectName, string inputJsonPath, bool headed)
        {
            string module = "semantic_harness._80_precheck.runtime_executability_precheck";
            string headedFlag = headed ? "--headed" : "";
            string args = $"-m {module} --project \"{projectName}\" --input \"{inputJsonPath}\" {headedFlag}";

            var psi = new ProcessStartInfo
            {
                FileName = PythonExecutable,
                Arguments = args,
                WorkingDirectory = PythonWorkingDirectory,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true,
            };

            LogHelper.Info($"[PrecheckRerun] Invoking: {PythonExecutable} {args} (cwd={PythonWorkingDirectory})");

            using var process = new Process { StartInfo = psi };
            process.Start();

            // Read stdout + stderr concurrently (deadlock-free).
            var stdoutTask = process.StandardOutput.ReadToEndAsync();
            var stderrTask = process.StandardError.ReadToEndAsync();

            bool exited = process.WaitForExit((int)ProcessTimeout.TotalMilliseconds);
            if (!exited)
            {
                try { process.Kill(true); } catch { /* best-effort */ }
                throw new TimeoutException($"Python precheck process timed out after {ProcessTimeout.TotalMinutes} min");
            }

            string stdout = await stdoutTask;
            string stderr = await stderrTask;

            if (process.ExitCode != 0)
            {
                throw new InvalidOperationException(
                    $"Python precheck exited with code {process.ExitCode}. stderr: {stderr}");
            }

            LogHelper.Info($"[PrecheckRerun] Python stdout: {stdout}");
            if (!string.IsNullOrEmpty(stderr))
            {
                LogHelper.Info($"[PrecheckRerun] Python stderr: {stderr}");
            }

            return stdout;
        }

        /// <summary>
        /// Update a single case's precheck fields in DB. When autoUnblock=true,
        /// also reset RunStatus from Blocked (6) to NoStart (1) — but only if the
        /// row's current RunStatus IS 6 (SQL WHERE clause guards this).
        /// Returns the number of rows actually affected (0 or 1). When
        /// autoUnblock=true and the row was Blocked, returns 1 (count as unblocked);
        /// when autoUnblock=true but the row was NOT Blocked, returns 0 (no unblock).
        /// This lets the caller count real unblocks without ever reading RunStatus
        /// as an enum (which would throw InvalidCastException via HackType).
        /// </summary>
        protected virtual async Task<int> UpdateCasePrecheckResultAsync(
            long testCaseId, string result, int? failedStep, string failedReason, bool autoUnblock,
            string uiDriftStatus = null, string uiDriftDetail = null)
        {
            var parameters = new List<System.Data.Common.DbParameter>
            {
                new Microsoft.Data.SqlClient.SqlParameter("@PrecheckResult", result),
                new Microsoft.Data.SqlClient.SqlParameter("@PrecheckFailedStep", (object)failedStep ?? DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@PrecheckFailedReason", (object)failedReason ?? DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@Id", testCaseId),
                new Microsoft.Data.SqlClient.SqlParameter("@UiDriftStatus", (object)uiDriftStatus ?? DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@UiDriftDetail", (object)uiDriftDetail ?? DBNull.Value),
            };

            // P5-UiDrift: stamp only when a status was provided (null keeps the
            // existing annotation — same guard as ExecutePrecheckBatchUpdateAsync).
            const string uiDriftClause = @",
                        UiDriftStatus = COALESCE(@UiDriftStatus, UiDriftStatus),
                        UiDriftDetail = CASE WHEN @UiDriftStatus IS NULL THEN UiDriftDetail ELSE @UiDriftDetail END";

            string sql;
            if (autoUnblock)
            {
                // Auto-unblock: reset RunStatus from Blocked (6) to NoStart (1)
                // so the case becomes eligible for the next batch run. The WHERE
                // RunStatus = 6 guard means only actually-blocked rows flip; if the
                // case was in a different state, 0 rows are affected.
                sql = $@"UPDATE [dbo].[TestCaseEntity]
                        SET PrecheckResult = @PrecheckResult,
                            PrecheckFailedStep = @PrecheckFailedStep,
                            PrecheckFailedReason = @PrecheckFailedReason,{uiDriftClause}
                            RunStatus = 1
                        WHERE Id = @Id AND RunStatus = 6";
                LogHelper.Info(
                    $"[PrecheckRerun] Auto-unblock attempt for case {testCaseId}: " +
                    $"PrecheckResult={result}, RunStatus Blocked→NoStart (only if currently Blocked)");
            }
            else
            {
                sql = $@"UPDATE [dbo].[TestCaseEntity]
                        SET PrecheckResult = @PrecheckResult,
                            PrecheckFailedStep = @PrecheckFailedStep,
                            PrecheckFailedReason = @PrecheckFailedReason{uiDriftClause}
                        WHERE Id = @Id";
            }

            return await _testCaseService.BaseRepository().ExecuteBySql(sql, parameters.ToArray());
        }

        // ── P0-3: batch write-back (case-level --include-precheck path) ──────

        /// <summary>
        /// Plain-int row state DTO. TestCaseEntity.RunStatus is an enum and
        /// materializing it via IDataReaderToList's HackType throws
        /// InvalidCastException — reading it as a plain int here avoids that
        /// (same reason UpdateCasePrecheckResultAsync avoids reading RunStatus).
        /// Public (not private/internal) because the overridable
        /// QueryPrecheckRowStatesAsync returns it and cross-assembly test
        /// subclasses must be able to construct instances (CS0050).
        /// </summary>
        public class PrecheckRowStateRow
        {
            public long Id { get; set; }
            public int RunStatus { get; set; }
            public string PrecheckResult { get; set; }
        }

        /// <summary>
        /// P0-3 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec): batch-write
        /// precheck verdicts to TestCaseEntity. Called by POST
        /// /TestCase/UpdatePrecheckResults, which the Python case-level pipeline's
        /// post-precheck hook (_post_precheck_results_to_api) invokes after running
        /// with --include-precheck.
        ///
        /// Why this exists: in case-level incremental mode (--batch / --case-id)
        /// import_postprocess does NOT run (cases are already in DB), so
        /// precheck_results.json was never persisted — the suite "Re-precheck
        /// After Edit" strategy showed stale PrecheckResult in the UI. This method
        /// closes that loop.
        ///
        /// Auto-unblock policy mirrors RerunPrecheckFailedAsync (spec "Open
        /// Questions" point 1): previous PrecheckResult=="failed" AND new verdict
        /// =="passed" AND RunStatus==Blocked(6) → reset to NoStart(1). Unlike
        /// UpdateCasePrecheckResultAsync's guarded SQL (which skips the whole
        /// update when RunStatus!=6), this path ALWAYS stamps the precheck fields
        /// and resets RunStatus via a CASE guard — so a failed-but-not-blocked
        /// row still gets its PrecheckResult corrected.
        ///
        /// Testability: SQL access goes through virtual methods
        /// (QueryPrecheckRowStatesAsync / ExecutePrecheckBatchUpdateAsync) so tests
        /// can override them without a real DB.
        /// </summary>
        public virtual async Task<UpdatePrecheckResultsResponse> UpdatePrecheckResultsBatchAsync(
            long projectId, List<UpdatePrecheckResultItem> updates)
        {
            var response = new UpdatePrecheckResultsResponse
            {
                Total = updates?.Count ?? 0,
            };
            if (updates == null || updates.Count == 0)
            {
                return response;
            }

            LogHelper.Info(
                $"[PrecheckRerun] UpdatePrecheckResultsBatch — projectId={projectId}, " +
                $"{updates.Count} update(s)");

            // 1. Read current (RunStatus, PrecheckResult) for the batch — needed
            //    for auto-unblock detection. Single SELECT per 900-id chunk
            //    (SQL Server IN-clause limit is 2100 parameters).
            var ids = updates.Select(u => u.TestCaseId).Distinct().ToList();
            var rowStates = await QueryPrecheckRowStatesAsync(ids);

            // 2. Per-update: normalize the verdict, stamp precheck fields,
            //    conditionally unblock. Per-case errors are collected (non-fatal)
            //    so one bad TestCaseId does not abort the batch.
            foreach (var u in updates)
            {
                try
                {
                    string newResult = NormalizePrecheckVerdict(u.PrecheckResult);
                    rowStates.TryGetValue(u.TestCaseId, out var state);
                    bool wasFailed = state != null && state.PrecheckResult == "failed";
                    bool wasBlocked = state != null && state.RunStatus == 6;
                    // Unblock candidate: failed → passed AND actually Blocked.
                    // The CASE guard in the SQL re-checks RunStatus=6, so even a
                    // stale in-memory state cannot wrongly unblock.
                    bool unblock = newResult == "passed" && wasFailed;

                    // P5-UiDrift: normalize the drift annotation; null (missing/
                    // unknown) keeps the existing DB value rather than clobbering.
                    string uiDriftStatus = NormalizeUiDriftStatus(u.UiDriftStatus);
                    string uiDriftDetail = uiDriftStatus == null
                        ? null
                        : (u.UiDriftDetail ?? string.Empty);

                    int rowsAffected = await ExecutePrecheckBatchUpdateAsync(
                        u.TestCaseId, newResult, u.FailedStep, u.FailedReason, unblock,
                        uiDriftStatus, uiDriftDetail);
                    if (rowsAffected > 0)
                    {
                        response.Updated++;
                        if (unblock && wasBlocked)
                        {
                            response.Unblocked++;
                        }
                    }
                    else
                    {
                        response.Errors.Add(
                            $"TestCaseId={u.TestCaseId}: not found (0 rows affected)");
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Error(
                        $"[PrecheckRerun] UpdatePrecheckResultsBatch — TestCaseId={u.TestCaseId} failed: {ex.Message}");
                    response.Errors.Add($"TestCaseId={u.TestCaseId}: {ex.Message}");
                }
            }

            LogHelper.Info(
                $"[PrecheckRerun] UpdatePrecheckResultsBatch done — updated={response.Updated}, " +
                $"unblocked={response.Unblocked}, errors={response.Errors.Count}");
            return response;
        }

        /// <summary>
        /// Normalize an incoming verdict to the closed set
        /// passed / failed / skipped / not_run (mirrors the Python precheck's
        /// _VALID_RESULTS). Anything else maps to "not_run" so a typo can never
        /// poison the DB with an unfilterable value.
        /// </summary>
        internal static string NormalizePrecheckVerdict(string verdict)
        {
            return verdict switch
            {
                "passed" => "passed",
                "failed" => "failed",
                "skipped" => "skipped",
                _ => "not_run",
            };
        }

        /// <summary>
        /// P5-UiDrift: normalize the drift annotation to the closed set
        /// clean / drifted / not_checked (mirrors the Python precheck's
        /// _annotate_ui_drift). Unlike NormalizePrecheckVerdict, a missing/
        /// unknown value returns NULL (not "not_checked") so an older caller
        /// that doesn't send the field cannot clobber an existing annotation.
        /// </summary>
        internal static string NormalizeUiDriftStatus(string status)
        {
            return status switch
            {
                "clean" => "clean",
                "drifted" => "drifted",
                "not_checked" => "not_checked",
                _ => null,
            };
        }

        /// <summary>
        /// Read (Id, RunStatus, PrecheckResult) for the given TestCaseIds.
        /// Virtual for tests. Returns Id → row-state map.
        /// </summary>
        protected virtual async Task<Dictionary<long, PrecheckRowStateRow>> QueryPrecheckRowStatesAsync(
            List<long> testCaseIds)
        {
            var result = new Dictionary<long, PrecheckRowStateRow>();
            foreach (var chunk in testCaseIds.Chunk(900))
            {
                var parameters = new List<System.Data.Common.DbParameter>();
                var idParams = new List<string>();
                for (int i = 0; i < chunk.Length; i++)
                {
                    string paramName = $"@Id{i}";
                    idParams.Add(paramName);
                    parameters.Add(new Microsoft.Data.SqlClient.SqlParameter(paramName, chunk[i]));
                }
                string sql = $@"SELECT Id, RunStatus, PrecheckResult
                                FROM [dbo].[TestCaseEntity]
                                WHERE Id IN ({string.Join(",", idParams)})";
                var rows = await _testCaseService.BaseRepository()
                    .FindList<PrecheckRowStateRow>(sql, parameters.ToArray());
                foreach (var row in rows)
                {
                    result[row.Id] = row;
                }
            }
            return result;
        }

        /// <summary>
        /// Single-statement batch update: ALWAYS stamps the precheck fields;
        /// when unblock=true, additionally resets RunStatus 6 (Blocked) → 1
        /// (NoStart) via a CASE guard (only actually-blocked rows flip — same
        /// guarantee as UpdateCasePrecheckResultAsync's WHERE RunStatus=6, but
        /// without skipping the precheck-field stamp for non-blocked rows).
        /// P5-UiDrift: when uiDriftStatus is non-null, also stamps
        /// UiDriftStatus/UiDriftDetail (null keeps the existing annotation —
        /// callers that predate the drift fields cannot clobber them).
        /// Virtual for tests. Returns rows affected (0 = unknown TestCaseId).
        /// </summary>
        protected virtual async Task<int> ExecutePrecheckBatchUpdateAsync(
            long testCaseId, string result, int? failedStep, string failedReason, bool unblock,
            string uiDriftStatus = null, string uiDriftDetail = null)
        {
            var parameters = new List<System.Data.Common.DbParameter>
            {
                new Microsoft.Data.SqlClient.SqlParameter("@PrecheckResult", result),
                new Microsoft.Data.SqlClient.SqlParameter("@PrecheckFailedStep", (object)failedStep ?? DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@PrecheckFailedReason", (object)failedReason ?? DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@Id", testCaseId),
                new Microsoft.Data.SqlClient.SqlParameter("@UiDriftStatus", (object)uiDriftStatus ?? DBNull.Value),
                new Microsoft.Data.SqlClient.SqlParameter("@UiDriftDetail", (object)uiDriftDetail ?? DBNull.Value),
            };
            string runStatusClause = unblock
                ? @",
                            RunStatus = CASE WHEN RunStatus = 6 THEN 1 ELSE RunStatus END"
                : "";
            // P5-UiDrift: stamp only when a status was provided; the detail
            // follows the status (a fresh status clears a stale detail).
            string uiDriftClause = @",
                            UiDriftStatus = COALESCE(@UiDriftStatus, UiDriftStatus),
                            UiDriftDetail = CASE WHEN @UiDriftStatus IS NULL THEN UiDriftDetail ELSE @UiDriftDetail END";
            string sql = $@"UPDATE [dbo].[TestCaseEntity]
                            SET PrecheckResult = @PrecheckResult,
                                PrecheckFailedStep = @PrecheckFailedStep,
                                PrecheckFailedReason = @PrecheckFailedReason{runStatusClause}{uiDriftClause}
                            WHERE Id = @Id";
            return await _testCaseService.BaseRepository().ExecuteBySql(sql, parameters.ToArray());
        }

        // ── Internal helpers ──────────────────────────────────────────────────

        /// <summary>
        /// Parse the Python precheck stdout (JSON summary) + read precheck_results.json
        /// for per-case details. Returns a combined payload.
        /// Virtual so tests can override (avoiding real file I/O). Internal so the
        /// return type (also internal) is consistently accessible; the test assembly
        /// accesses it via InternalsVisibleTo.
        /// </summary>
        internal virtual PrecheckOutputPayload ParsePrecheckOutput(string stdout, string projectName)
        {
            var payload = new PrecheckOutputPayload();

            // Parse stdout summary.
            if (!string.IsNullOrEmpty(stdout))
            {
                try
                {
                    var json = JObject.Parse(stdout.Trim());
                    payload.Status = json["status"]?.Value<string>() ?? "error";
                    payload.ResultsFile = json["results_file"]?.Value<string>();
                    if (payload.Status == "error")
                    {
                        payload.ErrorMessage = json["message"]?.Value<string>() ?? "Unknown error";
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[PrecheckRerun] Failed to parse stdout JSON: {ex.Message}");
                    payload.Status = "error";
                    payload.ErrorMessage = $"Failed to parse stdout: {ex.Message}";
                }
            }

            // Read precheck_results.json for per-case details.
            string resultsPath = payload.ResultsFile;
            if (string.IsNullOrEmpty(resultsPath))
            {
                // Default location: notes/{project}/harness/precheck_results.json
                // relative to the CMP repo root.
                resultsPath = Path.Combine(PythonWorkingDirectory, "notes", projectName, "harness", "precheck_results.json");
            }

            if (File.Exists(resultsPath))
            {
                try
                {
                    var resultsJson = JObject.Parse(File.ReadAllText(resultsPath, System.Text.Encoding.UTF8));
                    var resultsArray = resultsJson["results"] as JArray;
                    if (resultsArray != null)
                    {
                        foreach (var r in resultsArray)
                        {
                            payload.Results.Add(new PrecheckResultEntry
                            {
                                CaseName = r["case_name"]?.Value<string>() ?? "",
                                PrecheckResult = r["precheck_result"]?.Value<string>() ?? "not_run",
                                PrecheckFailedStep = r["precheck_failed_step"]?.Type == JTokenType.Null
                                    ? (int?)null
                                    : r["precheck_failed_step"]?.Value<int>(),
                                PrecheckFailedReason = r["precheck_failed_reason"]?.Type == JTokenType.Null
                                    ? null
                                    : r["precheck_failed_reason"]?.Value<string>(),
                                // P5-UiDrift: absent in older precheck_results.json → null (keep DB value).
                                UiDriftStatus = NormalizeUiDriftStatus(
                                    r["ui_drift_status"]?.Type == JTokenType.Null
                                        ? null
                                        : r["ui_drift_status"]?.Value<string>()),
                                UiDriftDetail = r["ui_drift_detail"]?.Type == JTokenType.Null
                                    ? null
                                    : r["ui_drift_detail"]?.Value<string>(),
                            });
                        }
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Warn($"[PrecheckRerun] Failed to read precheck_results.json: {ex.Message}");
                }
            }

            return payload;
        }

        /// <summary>
        /// Match a precheck result entry to a TestCaseEntity by name (or ID).
        /// The precheck uses case_name (from TestName), so we match by name first,
        /// then fall back to checking if the case_name contains the TestCaseId.
        /// </summary>
        internal static bool MatchCaseByName(string caseName, string testName, long testCaseId)
        {
            if (string.IsNullOrEmpty(caseName) && string.IsNullOrEmpty(testName)) return false;
            if (string.Equals(caseName, testName, StringComparison.OrdinalIgnoreCase)) return true;
            // Fallback: case_name may contain the TestCaseId (e.g. "TC-123 ...").
            return caseName?.Contains(testCaseId.ToString()) == true;
        }

        /// <summary>
        /// Decode the TestStepComplete JSON string into a list of step dicts
        /// with action + intent_hint. Returns empty list on parse failure.
        /// TestStepComplete is base64-encoded JSON. Supports two payload shapes:
        ///   1. Bare array:  <c>[{"step_no":1,...}, ...]</c>
        ///   2. Wrapped object:  <c>{"steps":[{"step_no":1,...}, ...], ...}</c>
        /// The wrapped-object shape is what the harness actually writes today
        /// (see <c>notes/.../tsc.json</c>). The bare-array branch is kept for
        /// backward compatibility with older rows. Without the wrapped-object
        /// branch, <c>JArray.Parse</c> throws and the method silently returns
        /// an empty list — the Python precheck then sees <c>steps: []</c> and
        /// treats every case as "No steps to run (empty case) — passed", which
        /// is a false-positive precheck pass.
        /// </summary>
        internal static List<JObject> DecodeTestStepComplete(string testStepComplete)
        {
            if (string.IsNullOrEmpty(testStepComplete))
            {
                return new List<JObject>();
            }

            try
            {
                string json = testStepComplete;
                // TestStepComplete may be base64-encoded (per ActualResult pattern).
                // Try base64 decode first; if it fails, treat as raw JSON.
                try
                {
                    byte[] bytes = Convert.FromBase64String(testStepComplete);
                    json = System.Text.Encoding.UTF8.GetString(bytes);
                }
                catch
                {
                    // Not base64 — use as-is.
                }

                json = json.Trim();
                // Wrapped-object shape: {"steps":[...], ...} — extract the steps array.
                if (json.StartsWith("{"))
                {
                    var obj = JObject.Parse(json);
                    if (obj["steps"] is JArray stepsArr)
                    {
                        return stepsArr.Cast<JObject>().ToList();
                    }
                    // Object without a "steps" field — nothing to run.
                    LogHelper.Warn($"[PrecheckRerun] TestStepComplete object has no 'steps' field; treating as empty");
                    return new List<JObject>();
                }

                // Bare-array shape: [{...}, ...]
                var parsed = JArray.Parse(json);
                return parsed.Cast<JObject>().ToList();
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[PrecheckRerun] Failed to decode TestStepComplete: {ex.Message}");
                return new List<JObject>();
            }
        }
    }

    // ── Internal DTOs for precheck output parsing ─────────────────────────────

    internal class PrecheckOutputPayload
    {
        public string Status { get; set; } = "ok";
        public string ErrorMessage { get; set; }
        public string ResultsFile { get; set; }
        public List<PrecheckResultEntry> Results { get; set; } = new();
    }

    internal class PrecheckResultEntry
    {
        public string CaseName { get; set; }
        public string PrecheckResult { get; set; }
        public int? PrecheckFailedStep { get; set; }
        public string PrecheckFailedReason { get; set; }

        /// <summary>P5-UiDrift: "clean" | "drifted" | "not_checked" (null when the Python run predates the field).</summary>
        public string UiDriftStatus { get; set; }

        /// <summary>P5-UiDrift: human-readable drift evidence (null when clean/not_checked).</summary>
        public string UiDriftDetail { get; set; }
    }
}
