using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Harness pipeline orchestrator BLL. Starts the Python semantic harness
    /// pipeline as a subprocess and streams stdout/stderr lines to a
    /// per-runId buffer that the frontend can poll.
    ///
    /// AI Augmentation (per spec §0.6 / §4):
    ///   - LLM plugins (L1-L7) are opt-in via `LlmAugmented=true` in
    ///     HarnessStartParams. The BLL passes `--llm-augmented` to the
    ///     subprocess AND forwards `AZURE_OPENAI_*` env vars.
    ///   - Auto-merge (per-run files, spec §0.6.2): L1-L6 plugin outputs
    ///     are merged directly into per-run JSON with `source: "llm"` tag.
    ///     Revert is provided by RevertArtifacts(runId) — deletes top-level
    ///     `source: "llm"` entries only (downstream NOT reverted, per spec).
    ///   - Quarantine (canonical files, spec §0.6.3): L7 fix suggestions
    ///     go to `notes/{project}/harness/_quarantine/`. Auto-promote trigger
    ///     fires at StartPipeline entry (BEFORE subprocess starts): suggestions
    ///     with validated_count >= 3 are git-applied to canonical files.
    ///   - Exit code strategy (spec §0.6.5): 0=success, 1=stage fail, 2=crash.
    ///     AI plugin failures never affect exit code.
    /// </summary>
    public class HarnessBLL
    {
        // ── Static run registry (per-process singleton) ───────────────────
        // runId → run state. Static so multiple controllers / requests share state.
        // NOTE (spec: harness-business-content-persist-to-db Task 3):
        //   The in-memory dict is the per-process CACHE for live subprocess
        //   handles + log buffers. The DURABLE source of truth for status /
        //   exitCode / timing is the HarnessRunEntity DB row, managed by
        //   _runBll. GetStatus falls back to DB when this dict misses
        //   (cross-machine / post-restart scenario).
        private static readonly ConcurrentDictionary<string, HarnessRunState> _runs =
            new ConcurrentDictionary<string, HarnessRunState>();

        private const int MaxLogLines = 5000;

        // ── DB persistence facade (spec Task 3) ─────────────────────────
        // Injected via constructor (default = new HarnessRunBLL()) so tests
        // can override with a mock. Non-blocking: all DB write failures log
        // warnings but do NOT raise — pipeline still runs with in-memory state.
        private readonly HarnessRunBLL _runBll;

        // spec: harness-business-content-persist-to-db Task 7
        // HarnessQuarantineSuggestionService — DB-backed quarantine audit-state
        // truth (status / validated_count / reviewer / promoted_time). The
        // local _quarantine/*.json files remain as the diff input (for git
        // apply); DB is the truth for cross-machine audit continuity.
        private readonly HarnessQuarantineSuggestionService _quarantineService;

        // ── Path resolution (see CmpRepoPaths) ────────────────────────────
        private static string RepoRoot => CmpRepoPaths.RepoRoot;

        private static string CmpRoot => CmpRepoPaths.CmpRoot;

        private static string PythonExe => CmpRepoPaths.PythonExecutable;

        /// <summary>
        /// DB connection for the Python harness subprocess: HARNESS_DB_CONN_STR env
        /// var overrides; otherwise the API's own SystemConfig:DBConnectionString.
        /// Without it the standardizer cannot read the original TSC and writes back
        /// a skeleton that drops "platform" and step expectations.
        /// </summary>
        private static string ResolveHarnessDbConnStr()
        {
            var fromEnv = Environment.GetEnvironmentVariable("HARNESS_DB_CONN_STR");
            return !string.IsNullOrEmpty(fromEnv) ? fromEnv : GlobalContext.SystemConfig?.DBConnectionString;
        }

        public HarnessBLL() : this(null, null) { }

        /// <summary>Test hook: allow injecting a mock HarnessRunBLL + quarantine service.</summary>
        internal HarnessBLL(HarnessRunBLL runBll, HarnessQuarantineSuggestionService quarantineService)
        {
            _runBll = runBll ?? new HarnessRunBLL();
            _quarantineService = quarantineService ?? new HarnessQuarantineSuggestionService();
        }

        /// <summary>
        /// Start a new harness pipeline run. Returns runId immediately;
        /// pipeline runs in background. Frontend polls GetStatusAsync(runId).
        /// </summary>
        public string StartPipeline(HarnessStartParams p)
        {
            var runId = Guid.NewGuid().ToString("N").Substring(0, 12);
            var slug = NormalizeProjectName(p.Project);

            LogHelper.Info(
                $"[HarnessBLL.StartPipeline] enter — runId={runId}, project={p?.Project}, "
                + $"slug={slug}, llmAugmented={p?.LlmAugmented ?? false}, "
                + $"autoExecute={p?.AutoExecute ?? false}, "
                + $"fromStage={p?.FromStage ?? "(none)"}");

            // ── DB persistence (spec Task 3): insert run row BEFORE subprocess starts ──
            // Best-effort: failure logs warning but does NOT block pipeline.
            // The row is created with status="running", SubprocessPid=null;
            // UpdateSubprocessPid is called after process.Start() succeeds.
            try
            {
                _runBll.InsertRunAsync(
                    runGuid: runId,
                    projectSlug: slug,
                    mode: p.Mode ?? "source-driven",
                    fromStage: p.FromStage,
                    llmAugmented: p.LlmAugmented,
                    skipRuntimeProbe: p.SkipRuntimeProbe,
                    skipPrecheck: p.SkipPrecheck,
                    skipSelfVerify: p.SkipSelfVerify).GetAwaiter().GetResult();
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[HarnessBLL.StartPipeline] DB InsertRun FAILED (non-blocking) — "
                    + $"runId={runId}, error={ex.Message}");
            }

            // ── L7 Quarantine auto-promote trigger (spec §0.6.3) ──────────
            // Fires BEFORE the pipeline subprocess starts. Suggestions with
            // validated_count >= 3 are git-applied to canonical files. Per
            // spec §0.6.3: "Auto-promotion is triggered at
            // HarnessBLL.StartPipeline() entry, BEFORE the pipeline subprocess
            // starts." Failure here is non-blocking — pipeline still runs.
            try
            {
                LogHelper.Info(
                    $"[HarnessBLL.StartPipeline] L7 quarantine auto-promote trigger — "
                    + $"runId={runId}, slug={slug} (per spec §0.6.3 — BEFORE subprocess starts)");
                PromoteReadyQuarantineSuggestions(slug);
            }
            catch (Exception ex)
            {
                // Non-blocking: promote failure must NOT prevent pipeline run.
                // The user will see warnings in the next pipeline run report.
                LogHelper.Warn(
                    $"[HarnessBLL] L7 quarantine promote failed (non-blocking): {ex.Message}");
            }

            // ── Theme 3 Cure: Seed default AgentAccountSecret from pipeline
            // login credentials (spec cure-framework-bugs-root-cause-plan Task 6).
            // When the user starts the pipeline with real credentials (e.g.
            // admin/123456), upsert the default AgentAccountSecret for the
            // project's default Environment so case EXECUTION (not just
            // runtime_census) uses the same real credentials. This closes the
            // gap where cases ran against placeholder INVALID!@#$ accounts.
            // Non-blocking: failure logs a warning but does NOT prevent the
            // pipeline run.
            if (!string.IsNullOrEmpty(p.LoginUsername)
                && !string.IsNullOrEmpty(p.LoginPassword))
            {
                try
                {
                    var dbRun = _runBll.GetRunAsync(runId).GetAwaiter().GetResult();
                    if (dbRun != null && dbRun.ProjectId > 0)
                    {
                        SeedDefaultAccountSecretAsync(
                            dbRun.ProjectId,
                            p.LoginUsername,
                            p.LoginPassword).GetAwaiter().GetResult();
                    }
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[HarnessBLL.StartPipeline] SeedDefaultAccountSecret FAILED "
                        + $"(non-blocking) — runId={runId}, error={ex.Message}");
                }
            }

            // Build python args. Required: --project. Optional: --from-stage.
            // Env vars HARNESS_LOGIN_USER / HARNESS_LOGIN_PASSWORD are passed
            // to the subprocess so it can log into the app.
            var args = $"-m semantic_harness._90_pipeline.run_pipeline --project {slug}";
            // Phase E Task E2 (cases-driven chain completion): --cases-only
            // makes the Python pipeline skip the source_probe/runtime_census
            // stages (scenario="cases_only") and read cases from the DB
            // Library instead — required for external SUTs with no local
            // source (e.g. Flow TMS). HarnessConsole sends mode as
            // "cases-driven" (EntryMode type); compare case-insensitively
            // and accept common spelling variants defensively. Source-driven
            // runs (any other mode value) build args unchanged.
            var casesModeNorm = (p.Mode ?? string.Empty).Trim().ToLowerInvariant()
                .Replace("-", "").Replace("_", "").Replace(" ", "");
            if (casesModeNorm == "casesdriven" || casesModeNorm == "casesonly")
            {
                args += " --cases-only";
            }
            if (!string.IsNullOrEmpty(p.FromStage))
            {
                args += $" --from-stage {p.FromStage}";
            }
            if (p.SkipRuntimeProbe)
            {
                args += " --skip-runtime-probe";
            }
            if (p.SkipPrecheck)
            {
                args += " --skip-precheck";
            }
            if (p.SkipSelfVerify)
            {
                args += " --skip-self-verify";
            }
            // Phase 1 (Plugin L1-L5/L7): pass --llm-augmented flag (spec §4
            // Principle 4 — opt-in). When env vars are missing, Python side
            // falls back to rule-based (no regression).
            if (p.LlmAugmented)
            {
                args += " --llm-augmented";
            }
            // Theme 5: pass --auto-execute flag. When set, the Python pipeline
            // runs Stage 12 (auto_execute) which enqueues all imported cases
            // via TestCaseEnqueueService. Default false (idempotent — cases
            // stay NotRun, Harness Console shows CTA banner).
            if (p.AutoExecute)
            {
                args += " --auto-execute";
            }

            var psi = new ProcessStartInfo
            {
                FileName = PythonExe,
                Arguments = args,
                WorkingDirectory = CmpRoot,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true,
            };
            // Make scripts/ importable (mirrors OntologyBLL).
            psi.EnvironmentVariables["PYTHONPATH"] = Path.Combine(CmpRoot, "scripts");
            // P-Fix-GlobalLlmRateCoordinator (2026-09-10): ALL pipeline
            // subprocesses must share ONE cross-process LLM sliding window —
            // RunCase/RunStage/ReProbe come through here, and concurrent
            // pipelines each with a private window multiply the Azure quota
            // (the 429 storm). See llm_rate_limiter.py for the reader side.
            psi.EnvironmentVariables["LLM_RATE_COORDINATION_FILE"] =
                Path.Combine(CmpRoot, ".state", "llm_rate_window.json");
            // ── Forward harness env vars to the subprocess ───────────────
            // The Python pipeline's prerun_checklist expects:
            //   - HARNESS_LOGIN_USER / HARNESS_LOGIN_PASSWORD  (app login)
            //   - HARNESS_SCRIPTS_DIR                          (CMP repo path)
            //   - HARNESS_DB_CONN_STR                          (DB connection)
            // User-supplied credentials come from HarnessStartParams (the
            // form on HarnessConsole). The other two are static / inherited.
            // We set them explicitly so the subprocess sees the correct
            // values even if the operator forgot to set them in their shell.
            if (!string.IsNullOrEmpty(p.LoginUsername))
            {
                psi.EnvironmentVariables["HARNESS_LOGIN_USER"] = p.LoginUsername;
            }
            if (!string.IsNullOrEmpty(p.LoginPassword))
            {
                // Canonical env var name (matches Python's census_probe.py
                // _find_login_credentials + prerun_checklist.template.json).
                // The legacy short form HARNESS_LOGIN_PASS is read as a
                // fallback by Python for backward compatibility.
                psi.EnvironmentVariables["HARNESS_LOGIN_PASSWORD"] = p.LoginPassword;
            }
            // Phase E realm-split fix (2026-09-21): the vars above are the
            // SUT app login (operator-supplied, e.g. a Flow TMS account).
            // Python's backend-API auth (_get_backend_auth_headers) logs into
            // THIS backend via /User/Login to read the DB Library — a
            // different realm. Inject the platform pair (appsettings
            // Orchestrator:Harness:DefaultLogin*) so DB Library reads work
            // even when the SUT account is unknown to this backend.
            var platUser = GlobalContext.Configuration?["Orchestrator:Harness:DefaultLoginUser"];
            var platPassword = GlobalContext.Configuration?["Orchestrator:Harness:DefaultLoginPassword"];
            if (!string.IsNullOrEmpty(platUser) && !string.IsNullOrEmpty(platPassword))
            {
                psi.EnvironmentVariables["HARNESS_PLATFORM_LOGIN_USER"] = platUser;
                psi.EnvironmentVariables["HARNESS_PLATFORM_LOGIN_PASSWORD"] = platPassword;
            }
            if (!string.IsNullOrEmpty(p.AppUrl))
            {
                psi.EnvironmentVariables["HARNESS_APP_URL"] = p.AppUrl;
            }
            // HARNESS_SCRIPTS_DIR: the Python pipeline uses this to resolve
            // the CMP root when running case_importer / restore_row_spec scripts.
            // We know this path (= CmpRoot), so set it explicitly.
            psi.EnvironmentVariables["HARNESS_SCRIPTS_DIR"] = CmpRoot;
            // spec: harness-business-content-persist-to-db Task 5
            // Pass RunGuid + ProjectId to the subprocess so the Python
            // pipeline_run_report.finalize() can upsert the report into
            // HarnessRunReportEntity (cross-machine visibility).
            //   - HARNESS_RUN_GUID: 12-char GUID matching HarnessRunEntity.RunGuid
            //     (inserted above by _runBll.InsertRunAsync). Used by the
            //     Python report writer as the primary key for upsert.
            //   - HARNESS_PROJECT_ID: numeric ProjectId (resolved from the
            //     project slug by HarnessRunBLL.ResolveProjectIdAsync). Used
            //     by the Python report writer as the FK to ProjectEntity.
            // Both env vars are optional — if missing, the Python side skips
            // DB upsert and saves the report locally only (graceful degrade).
            psi.EnvironmentVariables["HARNESS_RUN_GUID"] = runId;
            try
            {
                var dbRun = _runBll.GetRunAsync(runId).GetAwaiter().GetResult();
                if (dbRun != null && dbRun.ProjectId > 0)
                {
                    psi.EnvironmentVariables["HARNESS_PROJECT_ID"] = dbRun.ProjectId.ToString();
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[HarnessBLL.StartPipeline] Failed to resolve ProjectId for HARNESS_PROJECT_ID env var "
                    + $"(non-blocking — Python will skip DB upsert) — runId={runId}, error={ex.Message}");
            }
            var dbConnStr = ResolveHarnessDbConnStr();
            if (!string.IsNullOrEmpty(dbConnStr))
            {
                psi.EnvironmentVariables["HARNESS_DB_CONN_STR"] = dbConnStr;
            }
            // ── Pass Azure OpenAI config to Python subprocess ──────────────
            // P-Fix-AIConfig: Read from appsettings.json (Orchestrator:OpenAI
            // section) so the config travels with the code (checked in). No
            // manual env var setup needed by the operator.
            //
            // The Python harness llm_client.py reads:
            //   AZURE_OPENAI_ENDPOINT   ← Orchestrator:OpenAI:BaseUrl
            //   AZURE_OPENAI_API_KEY    ← Orchestrator:OpenAI:ApiKey
            //   AZURE_OPENAI_DEPLOYMENT ← Orchestrator:OpenAI:DeploymentName
            //
            // Env var override still works: if the operator sets
            // AZURE_OPENAI_* in their shell, those take precedence over
            // appsettings.json (per spec §4 Principle 4 — opt-in).
            var openAiBaseUrl = GlobalContext.Configuration?["Orchestrator:OpenAI:BaseUrl"];
            var openAiApiKey = GlobalContext.Configuration?["Orchestrator:OpenAI:ApiKey"];
            var openAiDeployment = GlobalContext.Configuration?["Orchestrator:OpenAI:DeploymentName"];

            // Env var override (highest priority)
            var envEndpoint = Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT");
            var envApiKey = Environment.GetEnvironmentVariable("AZURE_OPENAI_API_KEY");
            var envDeployment = Environment.GetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT");

            var finalEndpoint = !string.IsNullOrEmpty(envEndpoint) ? envEndpoint : openAiBaseUrl;
            var finalApiKey = !string.IsNullOrEmpty(envApiKey) ? envApiKey : openAiApiKey;
            var finalDeployment = !string.IsNullOrEmpty(envDeployment) ? envDeployment : openAiDeployment;

            if (!string.IsNullOrEmpty(finalEndpoint))
            {
                psi.EnvironmentVariables["AZURE_OPENAI_ENDPOINT"] = finalEndpoint;
            }
            if (!string.IsNullOrEmpty(finalApiKey))
            {
                psi.EnvironmentVariables["AZURE_OPENAI_API_KEY"] = finalApiKey;
            }
            if (!string.IsNullOrEmpty(finalDeployment))
            {
                psi.EnvironmentVariables["AZURE_OPENAI_DEPLOYMENT"] = finalDeployment;
            }
            LogHelper.Info(
                $"[HarnessBLL] AI config for subprocess: endpoint={(!string.IsNullOrEmpty(finalEndpoint) ? "SET" : "MISSING")}, " +
                $"apiKey={(!string.IsNullOrEmpty(finalApiKey) ? "SET" : "MISSING")}, " +
                $"deployment={finalDeployment ?? "MISSING"}, " +
                $"source={(!string.IsNullOrEmpty(envEndpoint) ? "env-var" : "appsettings.json")}");

            var state = new HarnessRunState
            {
                RunId = runId,
                Project = slug,
                Mode = p.Mode ?? "source-driven",
                Status = "running",
                StartedAt = DateTime.UtcNow,
                Params = p,
            };

            try
            {
                var process = new Process { StartInfo = psi, EnableRaisingEvents = true };
                state.Process = process;

                // Capture stdout + stderr line-by-line, append to buffer.
                // Also forward stderr to C# log file for diagnostics (spec:
                // Python script logs via loguru → stderr, which was previously
                // only in the in-memory per-runId buffer, making it invisible
                // in the C# log file).
                process.OutputDataReceived += (s, e) =>
                {
                    if (e.Data != null)
                    {
                        AppendLog(runId, "stdout", e.Data);
                    }
                };
                process.ErrorDataReceived += (s, e) =>
                {
                    if (e.Data != null)
                    {
                        AppendLog(runId, "stderr", e.Data);
                        // Forward Python stderr to C# log file so diagnostic
                        // messages (e.g. TSC persist warnings) are visible.
                        LogHelper.Info($"[Harness stderr] {e.Data}");
                    }
                };

                process.Start();
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();

                LogHelper.Info(
                    $"[HarnessBLL.StartPipeline] subprocess started — runId={runId}, "
                    + $"pid={process.Id}, workingDir={CmpRoot}, args={args} "
                    + "(args exclude credentials; HARNESS_LOGIN_* + AZURE_OPENAI_* passed via env)");

                // ── DB persistence (spec Task 3): update SubprocessPid ──
                // Best-effort: failure does NOT kill the subprocess — it's
                // already running. DB lag will be corrected by the next status
                // update from the process.Exited handler.
                try
                {
                    _runBll.UpdateSubprocessPidAsync(runId, process.Id).GetAwaiter().GetResult();
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[HarnessBLL.StartPipeline] DB UpdateSubprocessPid FAILED (non-blocking) — "
                        + $"runId={runId}, pid={process.Id}, error={ex.Message}");
                }

                // Register exit handler — update status, set ExitCode, FinishedAt.
                process.Exited += (s, e) =>
                {
                    var exitCode = process.ExitCode;
                    state.ExitCode = exitCode;
                    state.FinishedAt = DateTime.UtcNow;
                    // Exit code strategy (spec §0.6.5):
                    //   0 = rule-based pipeline succeeded (AI plugin status ignored)
                    //   1 = rule-based pipeline failed (any stage status="failed")
                    //   2 = pipeline crashed (subprocess error)
                    // AI plugin failures (L1-L7) never affect exit code — they
                    // only log warnings. CI/CD systems can run `--llm-augmented`
                    // without risking false negatives from LLM API issues.
                    state.Status = exitCode == 0 ? "success" : "failed";
                    AppendLog(runId, "stage", $"Pipeline exited with code {exitCode} — status: {state.Status}");

                    LogHelper.Info(
                        $"[HarnessBLL] subprocess exited — runId={runId}, pid={process.Id}, "
                        + $"exitCode={exitCode}, status={state.Status}, "
                        + $"durationSec={(state.FinishedAt.Value - state.StartedAt).TotalSeconds:F1}s "
                        + "(per spec §0.6.5: exit 0=PASS, 1=stage fail, 2=crash; AI plugin "
                        + "failures never affect exit code)");

                    // Per spec §0.6.3: increment validated_count for approved
                    // quarantine suggestions AFTER a successful execution
                    // (exit code 0 = rule-based path success).
                    if (exitCode == 0)
                    {
                        try
                        {
                            LogHelper.Info(
                                $"[HarnessBLL] exitCode=0 → incrementing validated_count "
                                + $"for approved quarantine suggestions — runId={runId}, slug={slug}");
                            IncrementQuarantineValidatedCount(slug);
                        }
                        catch (Exception ex)
                        {
                            LogHelper.Warn(
                                $"[HarnessBLL] IncrementQuarantineValidatedCount failed (non-blocking): {ex.Message}");
                        }
                    }
                    else
                    {
                        LogHelper.Info(
                            $"[HarnessBLL] exitCode={exitCode} (≠0) → NOT incrementing "
                            + $"validated_count (per spec §0.6.3 — only exit 0 counts) — "
                            + $"runId={runId}, slug={slug}");
                    }

                    // ── DB persistence (spec Task 3): update run status + exitCode ──
                    // Best-effort: failure does NOT raise — in-memory state already
                    // updated above. DB lag will be self-healed on next GetStatus call
                    // (which falls back to DB and marks abandoned if still "running").
                    try
                    {
                        _runBll.UpdateRunStatusAsync(runId, state.Status, exitCode, error: null).GetAwaiter().GetResult();
                    }
                    catch (Exception dbEx)
                    {
                        LogHelper.Warn(
                            $"[HarnessBLL] DB UpdateRunStatus FAILED (non-blocking) — "
                            + $"runId={runId}, status={state.Status}, exitCode={exitCode}, "
                            + $"error={dbEx.Message}");
                    }
                };

                _runs[runId] = state;
                LogHelper.Info(
                    $"[HarnessBLL.StartPipeline] exit — runId={runId} registered, "
                    + $"returning to caller immediately (subprocess runs in background)");
                return runId;
            }
            catch (Exception ex)
            {
                state.Status = "failed";
                state.FinishedAt = DateTime.UtcNow;
                state.ExitCode = -1;
                state.Error = ex.Message;
                AppendLog(runId, "error", $"Failed to start subprocess: {ex.Message}");
                _runs[runId] = state;
                LogHelper.Error(
                    $"[HarnessBLL.StartPipeline] subprocess start FAILED — runId={runId}, "
                    + $"error={ex.Message}");

                // ── DB persistence (spec Task 3): mark run as failed in DB ──
                // v1 missed this cleanup — DB row would stay "running" forever
                // after a subprocess start failure. Best-effort: failure only logs.
                try
                {
                    _runBll.UpdateRunStatusAsync(runId, "failed", -1, ex.Message).GetAwaiter().GetResult();
                }
                catch (Exception dbEx)
                {
                    LogHelper.Warn(
                        $"[HarnessBLL.StartPipeline] DB UpdateRunStatus (catch) FAILED (non-blocking) — "
                        + $"runId={runId}, error={dbEx.Message}");
                }
                return runId;
            }
        }

        /// <summary>
        /// Get current status + recent log lines for a pipeline run.
        /// `fromIndex` lets the client only fetch new lines (incremental polling).
        ///
        /// spec Task 3: DB fallback when in-memory registry misses.
        ///   - In-memory hit  → return live state (subprocess still attached).
        ///   - In-memory miss  → query DB:
        ///       * DB hit + status="running"  → backend restarted while
        ///         pipeline was running. Mark "abandoned" (the orphaned
        ///         subprocess may still be alive on another machine, but we
        ///         cannot reach it — user sees "abandoned" instead of stuck).
        ///       * DB hit + terminal status → return that status (history).
        ///       * DB miss                → "not_found".
        /// </summary>
        public HarnessStatusResult GetStatus(string runId, int fromIndex = 0)
        {
            if (_runs.TryGetValue(runId, out var state))
            {
                // In-memory hit — live subprocess (or recently exited) on this machine.
                var allLogs = state.Logs;
                var newLogs = fromIndex < allLogs.Count
                    ? allLogs.Skip(fromIndex).ToList()
                    : new List<HarnessLogLine>();

                return new HarnessStatusResult
                {
                    RunId = runId,
                    Project = state.Project,
                    Mode = state.Mode,
                    Status = state.Status,
                    StartedAt = state.StartedAt,
                    FinishedAt = state.FinishedAt,
                    ExitCode = state.ExitCode,
                    Error = state.Error,
                    CurrentStage = state.CurrentStage,
                    Logs = newLogs,
                    NextFromIndex = allLogs.Count,
                    TotalLogLines = allLogs.Count,
                };
            }

            // ── In-memory miss → DB fallback (spec Task 3) ──
            // Cross-machine / post-restart scenario: the run was started on
            // another machine (or before a backend restart), so we have no
            // live subprocess handle. We can still return status from DB.
            try
            {
                var dbRun = _runBll.GetRunAsync(runId).GetAwaiter().GetResult();
                if (dbRun == null)
                {
                    return new HarnessStatusResult
                    {
                        RunId = runId,
                        Status = "not_found",
                        Logs = new List<HarnessLogLine>(),
                        NextFromIndex = 0,
                    };
                }

                // DB shows "running" but in-memory has no subprocess handle →
                // the run was orphaned by a backend restart (or started on
                // another machine). Mark it "abandoned" so the frontend
                // doesn't show a stuck "running" state forever.
                if (dbRun.Status == "running")
                {
                    var reason = "Backend process no longer has a handle to this pipeline run "
                        + "(possible backend restart or cross-machine start).";
                    _runBll.MarkAbandonedAsync(runId, reason).GetAwaiter().GetResult();
                    dbRun.Status = "abandoned";
                    dbRun.Error = reason;
                    dbRun.FinishedAt = DateTime.UtcNow;
                }

                return new HarnessStatusResult
                {
                    RunId = runId,
                    Status = dbRun.Status,
                    StartedAt = dbRun.StartedAt,
                    FinishedAt = dbRun.FinishedAt,
                    ExitCode = dbRun.ExitCode,
                    Error = dbRun.Error,
                    // No live logs available — the log buffer was in-memory
                    // on the original machine and is lost on restart.
                    Logs = new List<HarnessLogLine>(),
                    NextFromIndex = 0,
                    TotalLogLines = 0,
                };
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[HarnessBLL.GetStatus] DB fallback FAILED — runId={runId}, "
                    + $"error={ex.Message}");
                return new HarnessStatusResult
                {
                    RunId = runId,
                    Status = "not_found",
                    Logs = new List<HarnessLogLine>(),
                    NextFromIndex = 0,
                };
            }
        }

        /// <summary>
        /// Cancel a running pipeline (kill the subprocess).
        ///
        /// spec Task 3: returns false (cannot cancel) when the run is not in
        /// the in-memory registry — meaning it was started on another machine
        /// or before a backend restart. The caller (HarnessController) maps
        /// false to a "cannot_cancel_cross_machine" message on the frontend.
        /// </summary>
        public bool Cancel(string runId)
        {
            LogHelper.Info($"[HarnessBLL.Cancel] enter — runId={runId}");
            if (!_runs.TryGetValue(runId, out var state))
            {
                // In-memory miss — pipeline was started on another machine
                // or before a backend restart. We cannot kill a subprocess we
                // don't have a handle to. Caller maps this to the frontend
                // message: "This pipeline was started on another machine.
                // Cancel is not supported across machines."
                LogHelper.Warn(
                    $"[HarnessBLL.Cancel] runId not found in registry — runId={runId} "
                    + "(started on another machine or before backend restart — "
                    + "returning false → frontend shows 'cannot_cancel_cross_machine')");

                // Still update DB status if the row exists and is "running",
                // so the UI reflects the operator's intent. Best-effort only.
                try
                {
                    _runBll.UpdateRunStatusAsync(runId, "cancelled", exitCode: null,
                        error: "Cancelled via cross-machine request (subprocess not killed — no handle).")
                        .GetAwaiter().GetResult();
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[HarnessBLL.Cancel] DB UpdateRunStatus FAILED (non-blocking) — "
                        + $"runId={runId}, error={ex.Message}");
                }
                return false;
            }
            try
            {
                if (state.Process != null && !state.Process.HasExited)
                {
                    LogHelper.Info(
                        $"[HarnessBLL.Cancel] killing subprocess tree — runId={runId}, "
                        + $"pid={state.Process.Id}");
                    state.Process.Kill(entireProcessTree: true);
                }
                else
                {
                    LogHelper.Info(
                        $"[HarnessBLL.Cancel] subprocess already exited — runId={runId}, "
                        + $"status={state.Status}");
                }
                state.Status = "cancelled";
                state.FinishedAt = DateTime.UtcNow;
                AppendLog(runId, "stage", "Pipeline cancelled by user");
                LogHelper.Info(
                    $"[HarnessBLL.Cancel] exit — runId={runId}, cancelled=true");

                // ── DB persistence (spec Task 3): mark cancelled in DB ──
                try
                {
                    _runBll.UpdateRunStatusAsync(runId, "cancelled", exitCode: null, error: null)
                        .GetAwaiter().GetResult();
                }
                catch (Exception dbEx)
                {
                    LogHelper.Warn(
                        $"[HarnessBLL.Cancel] DB UpdateRunStatus FAILED (non-blocking) — "
                        + $"runId={runId}, error={dbEx.Message}");
                }
                return true;
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[HarnessBLL.Cancel] FAILED to cancel — runId={runId}, "
                    + $"error={ex.Message}");
                return false;
            }
        }

        /// <summary>List recent runs (for dashboard) — DB-backed (spec Task 3).</summary>
        public List<HarnessStatusResult> ListRecent(int limit = 10)
        {
            // Primary source: DB (durable, cross-machine visible).
            // The static in-memory dict is per-process and not visible to
            // other machines — only used as a live-state cache for GetStatus.
            try
            {
                var dbRuns = _runBll.ListRecentRunsAsync(projectId: 0, limit: limit)
                    .GetAwaiter().GetResult();
                return dbRuns.Select(r => new HarnessStatusResult
                {
                    RunId = r.RunGuid,
                    Status = r.Status,
                    StartedAt = r.StartedAt,
                    FinishedAt = r.FinishedAt,
                    ExitCode = r.ExitCode,
                    Mode = r.Mode,
                }).ToList();
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[HarnessBLL.ListRecent] DB query FAILED — falling back to in-memory. "
                    + $"Error: {ex.Message}");
                // Fallback: in-memory registry (legacy behavior).
                return _runs.Values
                    .OrderByDescending(r => r.StartedAt)
                    .Take(limit)
                    .Select(r => new HarnessStatusResult
                    {
                        RunId = r.RunId,
                        Project = r.Project,
                        Mode = r.Mode,
                        Status = r.Status,
                        StartedAt = r.StartedAt,
                        FinishedAt = r.FinishedAt,
                        ExitCode = r.ExitCode,
                    })
                    .ToList();
            }
        }

        // ── Spec: restore-llm-fallback-with-throttling-and-incremental-harness Task 9 ──
        // Suite-level harness stage selection strategy.
        //
        // Suite cases are already generated + validated, so we MUST NOT run
        // case_generator (Stage 5) — it would overwrite existing cases. The
        // default strategy runs only the case-level sub-stages (standardize +
        // resolver) which refine IntentHints without regenerating cases.
        //
        // 5 strategies (per spec "suite 级 harness 的 stage 选择策略" + Task 15.5):
        //   1. "harness_suite" (default): --batch <ids> → standardize + resolver + scenario_coverage_check
        //   2. "reprobe_source": source_probe + runtime_census + standardize + resolver
        //      (TWO sequential commands: project-level stages then case-level)
        //   3. "reprecheck": --batch <ids> --include-precheck → standardize + resolver + precheck
        //   4. "full_reharness": --full → all 8 stages (DANGEROUS — regenerates cases)
        //   5. "standardize_resolver_only" (Task 15.5): --batch <ids> --skip scenario_coverage_check
        //      → standardize + resolver only (for runtime delegation when a case was edited)

        /// <summary>
        /// Build CLI args for the 5 suite-level harness strategies.
        /// Returns a list of arg strings — one per python invocation.
        /// Most strategies return a single command; "reprobe_source" returns
        /// TWO commands (project-level stages, then case-level stages).
        ///
        /// This method is pure (no side effects) so it can be unit-tested
        /// without starting subprocesses.
        /// </summary>
        public static List<string> BuildSuiteCliArgs(
            string strategy,
            string projectSlug,
            IReadOnlyList<long> caseIds)
        {
            if (string.IsNullOrWhiteSpace(projectSlug))
            {
                throw new ArgumentException("projectSlug must not be empty", nameof(projectSlug));
            }

            var idsCsv = caseIds != null && caseIds.Count > 0
                ? string.Join(",", caseIds)
                : "";

            // Base args common to all invocations.
            string baseArgs = $"-m semantic_harness._90_pipeline.run_pipeline --project {projectSlug}";

            switch ((strategy ?? "harness_suite").ToLowerInvariant())
            {
                case "harness_suite":
                    // Default: standardize + resolver only (case-level mode).
                    // --batch triggers case-level mode which skips all 8
                    // STAGE_ORDER + case_generator.
                    if (string.IsNullOrEmpty(idsCsv))
                    {
                        throw new ArgumentException(
                            "harness_suite strategy requires at least one caseId",
                            nameof(caseIds));
                    }
                    return new List<string>
                    {
                        $"{baseArgs} --batch {idsCsv}",
                    };

                case "reprobe_source":
                    // source_probe + runtime_census (project-level) then
                    // standardize + resolver (case-level). TWO commands.
                    if (string.IsNullOrEmpty(idsCsv))
                    {
                        throw new ArgumentException(
                            "reprobe_source strategy requires at least one caseId",
                            nameof(caseIds));
                    }
                    // Command 1: run source_probe + runtime_census only.
                    // --from-stage source_probe starts from Stage 1.
                    // --skip for stages 3-8 (semantic_builder through import_postprocess).
                    var cmd1 = $"{baseArgs} --from-stage source_probe"
                        + " --skip semantic_builder"
                        + " --skip semantic_finalize"
                        + " --skip case_generator"
                        + " --skip validation"
                        + " --skip precheck"
                        + " --skip import_postprocess";
                    // Command 2: standardize + resolver for selected cases.
                    var cmd2 = $"{baseArgs} --batch {idsCsv}";
                    return new List<string> { cmd1, cmd2 };

                case "reprecheck":
                    // standardize + resolver + precheck (case-level mode).
                    if (string.IsNullOrEmpty(idsCsv))
                    {
                        throw new ArgumentException(
                            "reprecheck strategy requires at least one caseId",
                            nameof(caseIds));
                    }
                    return new List<string>
                    {
                        $"{baseArgs} --batch {idsCsv} --include-precheck",
                    };

                case "full_reharness":
                    // Full 8-stage pipeline (DANGEROUS — regenerates cases).
                    // Per spec: "慎用" (use with caution). Caller MUST confirm.
                    return new List<string>
                    {
                        $"{baseArgs} --full",
                    };

                case "standardize_resolver_only":
                    // Task 15.5: Standardize + resolver only (skip scenario_coverage_check).
                    // Used for runtime delegation when a case was edited (dirty flag).
                    // --batch triggers case-level mode which by default runs
                    // [standardize, resolver, scenario_coverage_check];
                    // --skip scenario_coverage_check excludes the project-level
                    // coverage check (not relevant for single-case re-standardize).
                    if (string.IsNullOrEmpty(idsCsv))
                    {
                        throw new ArgumentException(
                            "standardize_resolver_only strategy requires at least one caseId",
                            nameof(caseIds));
                    }
                    return new List<string>
                    {
                        $"{baseArgs} --batch {idsCsv} --skip scenario_coverage_check",
                    };

                default:
                    throw new ArgumentException(
                        $"Unknown strategy: '{strategy}'. " +
                        "Expected: harness_suite / reprobe_source / reprecheck / full_reharness / standardize_resolver_only",
                        nameof(strategy));
            }
        }

        /// <summary>
        /// Build CLI args for a single-case harness run.
        /// Returns the args string for one python invocation.
        /// </summary>
        public static string BuildCaseCliArgs(string projectSlug, long caseId, string stages)
        {
            if (string.IsNullOrWhiteSpace(projectSlug))
            {
                throw new ArgumentException("projectSlug must not be empty", nameof(projectSlug));
            }
            if (caseId <= 0)
            {
                throw new ArgumentException("caseId must be positive", nameof(caseId));
            }

            var baseArgs = $"-m semantic_harness._90_pipeline.run_pipeline --project {projectSlug} --case-id {caseId}";
            if (string.IsNullOrWhiteSpace(stages))
            {
                // Default: standardize + resolver + scenario_coverage_check +
                // quality_gate (case-level mode, DEFAULT_CASE_LEVEL_STAGES).
                return baseArgs;
            }
            // Validate stages — only accept case-level sub-stages.
            // P0-1/P0-2 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec):
            //   - scenario_coverage_check: verifies the 8 LLM fallback
            //     scenarios are covered after re-harness.
            //   - quality_gate: static dry-run audit of DB cases (no browser).
            //   - precheck: runtime executability precheck (browser) — NOT a
            //     --stage value; maps to the --include-precheck flag.
            var validStages = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            {
                "standardize", "resolver", "scenario_coverage_check", "quality_gate",
            };
            var stageParts = new List<string>();
            var includePrecheck = false;
            foreach (var s in stages.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
            {
                if (s.Equals("precheck", StringComparison.OrdinalIgnoreCase))
                {
                    includePrecheck = true;
                    continue;
                }
                if (!validStages.Contains(s))
                {
                    throw new ArgumentException(
                        $"Invalid stage '{s}'. Expected: standardize / resolver / scenario_coverage_check / quality_gate / precheck. " +
                        "Use BuildSuiteCliArgs for project-level stages.",
                        nameof(stages));
                }
                // Canonical lowercase — Python's CASE_LEVEL_STAGES validation
                // is case-sensitive downstream.
                stageParts.Add(validStages.First(v => v.Equals(s, StringComparison.OrdinalIgnoreCase)));
            }
            var args = baseArgs;
            if (stageParts.Count > 0)
            {
                args += $" --stage {string.Join(",", stageParts)}";
            }
            if (includePrecheck)
            {
                args += " --include-precheck";
            }
            return args;
        }

        /// <summary>
        /// Build CLI args for a batch single-stage run (all DB cases).
        /// Returns the args string for one python invocation.
        /// </summary>
        public static string BuildStageCliArgs(string projectSlug, string stage)
        {
            if (string.IsNullOrWhiteSpace(projectSlug))
            {
                throw new ArgumentException("projectSlug must not be empty", nameof(projectSlug));
            }
            // P0-1 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec):
            // quality_gate — static dry-run audit of ALL DB cases (no browser),
            // used by the HarnessConsole "Batch Dry-run" button. Python's
            // batch --stage path enumerates DB cases via
            // POST /TestCase/GetTestCasePageList then runs the case-level
            // quality_gate sub-stage per case.
            // P0-2: scenario_coverage_check — batch coverage scan of the 8
            // LLM fallback scenarios across all DB cases.
            var validStages = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            {
                "standardize", "resolver", "scenario_coverage_check", "quality_gate",
            };
            if (string.IsNullOrWhiteSpace(stage) || !validStages.Contains(stage.Trim()))
            {
                throw new ArgumentException(
                    $"Invalid stage '{stage}'. Expected: standardize / resolver / scenario_coverage_check / quality_gate",
                    nameof(stage));
            }
            // Emit the canonical lowercase form — Python's CASE_LEVEL_STAGES
            // validation is case-sensitive, so forwarding the caller's
            // original casing (e.g. "Quality_Gate") would fail downstream.
            var canonicalStage = validStages.First(s => s.Equals(stage.Trim(), StringComparison.OrdinalIgnoreCase));
            return $"-m semantic_harness._90_pipeline.run_pipeline --project {projectSlug} --stage {canonicalStage}";
        }

        /// <summary>
        /// Build CLI args for a re-probe source run (project-level stages only).
        /// Returns the args string for one python invocation.
        /// This runs source_probe + runtime_census, skipping stages 3-8.
        /// </summary>
        public static string BuildReProbeCliArgs(string projectSlug)
        {
            if (string.IsNullOrWhiteSpace(projectSlug))
            {
                throw new ArgumentException("projectSlug must not be empty", nameof(projectSlug));
            }
            return $"-m semantic_harness._90_pipeline.run_pipeline --project {projectSlug}"
                + " --from-stage source_probe"
                + " --skip semantic_builder"
                + " --skip semantic_finalize"
                + " --skip case_generator"
                + " --skip validation"
                + " --skip precheck"
                + " --skip import_postprocess";
        }

        /// <summary>
        /// Build CLI args for a drift one-click recovery run
        /// (detection → triage → rerun/regenerate → report).
        /// Returns the args string for one python invocation.
        /// (spec: drift-one-click-recovery-suite Task 4)
        /// </summary>
        public static string BuildDriftRecoveryCliArgs(string project, string environmentId)
        {
            if (string.IsNullOrWhiteSpace(project))
            {
                throw new ArgumentException("project must not be empty", nameof(project));
            }
            if (string.IsNullOrWhiteSpace(environmentId))
            {
                throw new ArgumentException("environmentId must not be empty", nameof(environmentId));
            }
            return $"-m semantic_harness._90_pipeline.drift_recovery --project {project}"
                + $" --environment-id {environmentId}";
        }

        /// <summary>
        /// Filter suite cases by the given filter criteria.
        /// Returns the list of case IDs that match ALL provided filters
        /// (filters that are null/empty are skipped).
        ///
        /// Filter criteria (per spec SubTask 9.4):
        ///   - caseStatus: "failed" / "passed" / "not_run" (queries latest RunHistory)
        ///   - llmEligible: true / false (queries TestCaseEntity.LlmFallbackEligible)
        ///   - staleBefore: ISO time (queries TestCaseEntity.IntentHintObtainedAt < staleBefore)
        ///   - staleOnly: when true, only include cases where BaseModifyTime >
        ///     IntentHintObtainedAt (case was edited after last standardize) OR
        ///     IntentHintObtainedAt is null (never harnessed). Task 15.6.
        ///   - tag: substring match on TestCaseEntity.Tag or TestCaseEntity.Module
        /// </summary>
        public async Task<List<long>> FilterSuiteCasesAsync(
            long suiteId,
            string caseStatus = null,
            bool? llmEligible = null,
            DateTime? staleBefore = null,
            string tag = null,
            bool staleOnly = false,
            List<string> caseIds = null)
        {
            if (suiteId <= 0)
            {
                throw new ArgumentException("suiteId must be positive", nameof(suiteId));
            }

            // 1. Resolve suite → case IDs (SuiteEntity.TestCaseIds is comma-separated).
            var suiteBll = new SuiteBLL();
            var suiteResult = await suiteBll.GetEntity(suiteId);
            if (suiteResult?.Data == null)
            {
                throw new InvalidOperationException($"Suite not found: id={suiteId}");
            }
            if (string.IsNullOrWhiteSpace(suiteResult.Data.TestCaseIds))
            {
                LogHelper.Info(
                    $"[HarnessBLL.FilterSuiteCasesAsync] suite={suiteId} has no TestCaseIds — returning empty list");
                return new List<long>();
            }

            var allCaseIds = suiteResult.Data.TestCaseIds
                .Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
                .Select(s => s.ParseToLong())
                .Where(id => id > 0)
                .ToList();

            if (allCaseIds.Count == 0)
            {
                return new List<long>();
            }

            // 1b. Explicit allow-list (P-Fix-BatchStandardize-Scope): intersect
            // with suite membership — the selection can only NARROW the scope,
            // never widen it (a stale/foreign id is simply ignored).
            if (caseIds != null && caseIds.Count > 0)
            {
                var allow = new HashSet<long>(
                    caseIds
                        .Where(s => long.TryParse(s?.Trim(), out var _))
                        .Select(s => long.Parse(s.Trim())));
                allCaseIds = allCaseIds.Where(allow.Contains).ToList();
                LogHelper.Info(
                    $"[HarnessBLL.FilterSuiteCasesAsync] suite={suiteId} " +
                    $"caseIds allow-list={caseIds.Count} → matched={allCaseIds.Count}");
                if (allCaseIds.Count == 0)
                {
                    return new List<long>();
                }
            }

            // 2. Fetch TestCaseEntity for each case (for LlmFallbackEligible,
            //    IntentHintObtainedAt, Tag, Module filters).
            var testCaseService = new TestCaseService();
            var cases = new List<TestCaseEntity>();
            foreach (var caseId in allCaseIds)
            {
                var entity = await testCaseService.GetEntity(caseId);
                if (entity != null)
                {
                    cases.Add(entity);
                }
            }

            var filtered = cases.AsEnumerable();

            // 3. Apply llmEligible filter.
            if (llmEligible.HasValue)
            {
                filtered = filtered.Where(c => c.LlmFallbackEligible == llmEligible.Value);
            }

            // 4. Apply staleBefore filter.
            if (staleBefore.HasValue)
            {
                // staleBefore = "re-harness cases whose IntentHintObtainedAt is
                // BEFORE this timestamp" (i.e. stale cases).
                // NULL IntentHintObtainedAt = never harnessed → always stale.
                filtered = filtered.Where(c =>
                    c.IntentHintObtainedAt == null || c.IntentHintObtainedAt < staleBefore.Value);
            }

            // 4b. Apply staleOnly filter (Task 15.6).
            // staleOnly = "only re-harness cases whose BaseModifyTime >
            // IntentHintObtainedAt" (case was edited after last standardize).
            // NULL IntentHintObtainedAt = never harnessed → always stale.
            // NULL BaseModifyTime = never modified → not stale (unless never harnessed).
            if (staleOnly)
            {
                filtered = filtered.Where(c =>
                    c.IntentHintObtainedAt == null ||
                    (c.BaseModifyTime != null && c.BaseModifyTime.Value > c.IntentHintObtainedAt.Value));
            }

            // 5. Apply tag filter (matches Tag OR Module, case-insensitive contains).
            if (!string.IsNullOrWhiteSpace(tag))
            {
                var tagLower = tag.Trim().ToLowerInvariant();
                filtered = filtered.Where(c =>
                    (!string.IsNullOrEmpty(c.Tag) && c.Tag.ToLowerInvariant().Contains(tagLower)) ||
                    (!string.IsNullOrEmpty(c.Module) && c.Module.ToLowerInvariant().Contains(tagLower)));
            }

            // 6. Apply caseStatus filter (queries latest RunHistory).
            if (!string.IsNullOrWhiteSpace(caseStatus))
            {
                var statusLower = caseStatus.Trim().ToLowerInvariant();
                var runHistoryService = new TestCaseRunHistoryEntityService();
                var statusMap = new Dictionary<long, int>(); // caseId → RunResult int
                foreach (var c in filtered.ToList())
                {
                    var latest = await runHistoryService.GetLatestByTestCaseId(c.Id ?? 0);
                    statusMap[c.Id ?? 0] = latest?.RunResult != null
                        ? (int)latest.RunResult
                        : 0; // No RunHistory → NotRun
                }

                // TestCaseRunResult enum: NotRun=0, Success=1, Failure=2, Cancelled=3, Blocked=4
                int targetResult = statusLower switch
                {
                    "passed" => 1,   // Success
                    "failed" => 2,   // Failure
                    "not_run" => 0,  // NotRun
                    _ => throw new ArgumentException(
                        $"Invalid caseStatus '{caseStatus}'. Expected: passed / failed / not_run",
                        nameof(caseStatus)),
                };

                filtered = filtered.Where(c =>
                    statusMap.TryGetValue(c.Id ?? 0, out var result) && result == targetResult);
            }

            var resultIds = filtered.Select(c => c.Id ?? 0).Where(id => id > 0).ToList();
            LogHelper.Info(
                $"[HarnessBLL.FilterSuiteCasesAsync] suite={suiteId}, " +
                $"totalCases={allCaseIds.Count}, filteredCases={resultIds.Count}, " +
                $"filters=[caseStatus={caseStatus ?? "(none)"}, llmEligible={llmEligible?.ToString() ?? "(none)"}, " +
                $"staleBefore={staleBefore?.ToString("o") ?? "(none)"}, staleOnly={staleOnly}, tag={tag ?? "(none)"}]");
            return resultIds;
        }

        /// <summary>
        /// Resolve a project's numeric ID to its slug (normalized name).
        /// Used by suite-level harness to build CLI args.
        /// </summary>
        public async Task<string> ResolveProjectSlugAsync(long projectId)
        {
            if (projectId <= 0)
            {
                throw new ArgumentException("projectId must be positive", nameof(projectId));
            }
            var projectBll = new ProjectBLL();
            var result = await projectBll.GetEntity(projectId);
            if (result?.Data == null)
            {
                throw new InvalidOperationException($"Project not found: id={projectId}");
            }
            return NormalizeProjectName(result.Data.Name ?? "");
        }

        /// <summary>
        /// Start a suite-level harness pipeline run.
        /// Returns jobId immediately; pipeline runs in background.
        /// Frontend polls GetStatus(jobId) for progress.
        ///
        /// Per spec SubTask 9.5 — 5 strategies:
        ///   "harness_suite" (default): standardize + resolver + scenario_coverage_check
        ///   "reprobe_source": source_probe + runtime_census + standardize + resolver
        ///   "reprecheck": standardize + resolver + precheck
        ///   "full_reharness": all 8 stages (DANGEROUS)
        ///   "standardize_resolver_only" (Task 15.5): standardize + resolver only
        /// </summary>
        public async Task<string> StartSuitePipeline(SuiteHarnessParams p)
        {
            if (p == null || p.SuiteId <= 0)
            {
                throw new ArgumentException("SuiteId must be positive", nameof(p));
            }

            var strategy = string.IsNullOrWhiteSpace(p.Strategy) ? "harness_suite" : p.Strategy;

            LogHelper.Info(
                $"[HarnessBLL.StartSuitePipeline] enter — suiteId={p.SuiteId}, strategy={strategy}, " +
                $"caseStatus={p.CaseStatus ?? "(none)"}, llmEligible={p.LlmEligible?.ToString() ?? "(none)"}, " +
                $"staleBefore={p.StaleBefore?.ToString("o") ?? "(none)"}, staleOnly={p.StaleOnly}, tag={p.Tag ?? "(none)"}, " +
                $"caseIds={(p.CaseIds != null ? p.CaseIds.Count.ToString() + " selected" : "(none)")}");

            // 1. Resolve suite → project slug.
            var suiteBll = new SuiteBLL();
            var suiteResult = await suiteBll.GetEntity(p.SuiteId);
            if (suiteResult?.Data == null)
            {
                throw new InvalidOperationException($"Suite not found: id={p.SuiteId}");
            }
            var projectSlug = await ResolveProjectSlugAsync(suiteResult.Data.ProjectId);

            // 2. Filter cases.
            var caseIds = await FilterSuiteCasesAsync(
                p.SuiteId, p.CaseStatus, p.LlmEligible, p.StaleBefore, p.Tag, p.StaleOnly, p.CaseIds);

            if (caseIds.Count == 0 && strategy != "full_reharness")
            {
                LogHelper.Warn(
                    $"[HarnessBLL.StartSuitePipeline] suite={p.SuiteId} has 0 cases after filtering — " +
                    "starting pipeline anyway (Python side will report 'no cases found')");
            }

            // 3. Build CLI args for the strategy.
            var cliCommands = BuildSuiteCliArgs(strategy, projectSlug, caseIds);
            LogHelper.Info(
                $"[HarnessBLL.StartSuitePipeline] suite={p.SuiteId}, strategy={strategy}, " +
                $"caseCount={caseIds.Count}, commands={cliCommands.Count}, " +
                $"firstCmd={cliCommands[0]}");

            // 4. Start subprocess (chain commands if 2).
            var mode = $"suite-{strategy}";
            var jobId = await StartHarnessSubprocessAsync(projectSlug, cliCommands, mode);

            LogHelper.Info(
                $"[HarnessBLL.StartSuitePipeline] exit — suiteId={p.SuiteId}, jobId={jobId}, " +
                $"strategy={strategy}, caseCount={caseIds.Count}");
            return jobId;
        }

        /// <summary>
        /// Start a single-case harness pipeline run.
        /// Returns jobId immediately; pipeline runs in background.
        /// </summary>
        public async Task<string> StartCasePipeline(CaseHarnessParams p)
        {
            if (p == null || p.CaseId <= 0)
            {
                throw new ArgumentException("CaseId must be positive", nameof(p));
            }

            LogHelper.Info(
                $"[HarnessBLL.StartCasePipeline] enter — caseId={p.CaseId}, stages={p.Stages ?? "(default)"}");

            // Resolve project slug from the case's ProjectId.
            var testCaseService = new TestCaseService();
            var testCase = await testCaseService.GetEntity(p.CaseId);
            if (testCase == null)
            {
                throw new InvalidOperationException($"TestCase not found: id={p.CaseId}");
            }
            var projectSlug = await ResolveProjectSlugAsync(testCase.ProjectId);

            var cliArgs = BuildCaseCliArgs(projectSlug, p.CaseId, p.Stages);
            var mode = string.IsNullOrWhiteSpace(p.Stages) ? "case-default" : $"case-{p.Stages}";
            var jobId = await StartHarnessSubprocessAsync(projectSlug, new List<string> { cliArgs }, mode);

            LogHelper.Info(
                $"[HarnessBLL.StartCasePipeline] exit — caseId={p.CaseId}, jobId={jobId}, stages={p.Stages ?? "(default)"}");
            return jobId;
        }

        /// <summary>
        /// Start a batch single-stage harness run (all DB cases for a project).
        /// Returns jobId immediately; pipeline runs in background.
        /// </summary>
        public async Task<string> StartStagePipeline(StageHarnessParams p)
        {
            if (p == null || p.ProjectId <= 0)
            {
                throw new ArgumentException("ProjectId must be positive", nameof(p));
            }

            LogHelper.Info(
                $"[HarnessBLL.StartStagePipeline] enter — projectId={p.ProjectId}, stage={p.Stage}");

            var projectSlug = await ResolveProjectSlugAsync(p.ProjectId);
            var cliArgs = BuildStageCliArgs(projectSlug, p.Stage);
            var mode = $"batch-{p.Stage}";
            var jobId = await StartHarnessSubprocessAsync(projectSlug, new List<string> { cliArgs }, mode);

            LogHelper.Info(
                $"[HarnessBLL.StartStagePipeline] exit — projectId={p.ProjectId}, jobId={jobId}, stage={p.Stage}");
            return jobId;
        }

        /// <summary>
        /// Start a re-probe source harness run (source_probe + runtime_census only).
        /// Returns jobId immediately; pipeline runs in background.
        /// </summary>
        public async Task<string> StartReProbePipeline(ReProbeHarnessParams p)
        {
            if (p == null || p.ProjectId <= 0)
            {
                throw new ArgumentException("ProjectId must be positive", nameof(p));
            }

            LogHelper.Info(
                $"[HarnessBLL.StartReProbePipeline] enter — projectId={p.ProjectId}");

            var projectSlug = await ResolveProjectSlugAsync(p.ProjectId);
            var cliArgs = BuildReProbeCliArgs(projectSlug);
            var mode = "reprobe-source";
            var jobId = await StartHarnessSubprocessAsync(projectSlug, new List<string> { cliArgs }, mode);

            LogHelper.Info(
                $"[HarnessBLL.StartReProbePipeline] exit — projectId={p.ProjectId}, jobId={jobId}");
            return jobId;
        }

        /// <summary>
        /// Start a drift one-click recovery pipeline run (detection → triage →
        /// rerun/regenerate → report). Returns jobId immediately; pipeline runs
        /// in background. Frontend polls GetStatus(jobId) for progress.
        /// (spec: drift-one-click-recovery-suite Task 4)
        /// </summary>
        public async Task<string> StartDriftRecoveryPipeline(long projectId, string environmentId)
        {
            if (projectId <= 0)
            {
                throw new ArgumentException("ProjectId must be positive", nameof(projectId));
            }
            if (string.IsNullOrWhiteSpace(environmentId))
            {
                throw new ArgumentException("environmentId must not be empty", nameof(environmentId));
            }

            LogHelper.Info(
                $"[HarnessBLL.StartDriftRecoveryPipeline] enter — projectId={projectId}, environmentId={environmentId}");

            var projectSlug = await ResolveProjectSlugAsync(projectId);
            var cliArgs = BuildDriftRecoveryCliArgs(projectSlug, environmentId);
            var mode = "drift-recovery";
            var jobId = await StartHarnessSubprocessAsync(projectSlug, new List<string> { cliArgs }, mode);

            LogHelper.Info(
                $"[HarnessBLL.StartDriftRecoveryPipeline] exit — projectId={projectId}, jobId={jobId}");
            return jobId;
        }

        /// <summary>
        /// Internal helper: start a harness subprocess with the given CLI args.
        /// Handles:
        ///   - runId generation
        ///   - DB row insertion (best-effort)
        ///   - env var setup (AZURE_OPENAI_*, HARNESS_*)
        ///   - stdout/stderr capture
        ///   - exit handler with DB status update
        ///
        /// When cliCommands contains 2 entries, they are chained via
        /// `cmd /c "cmd1 && cmd2"` so both run sequentially in one subprocess.
        /// </summary>
        private async Task<string> StartHarnessSubprocessAsync(
            string projectSlug,
            List<string> cliCommands,
            string mode)
        {
            var runId = Guid.NewGuid().ToString("N").Substring(0, 12);
            LogHelper.Info(
                $"[HarnessBLL.StartHarnessSubprocess] enter — runId={runId}, " +
                $"project={projectSlug}, mode={mode}, commands={cliCommands.Count}");

            // Build the full command line. When 2 commands, chain with && via cmd /c.
            string fileName;
            string arguments;
            if (cliCommands.Count == 1)
            {
                fileName = PythonExe;
                arguments = cliCommands[0];
            }
            else
            {
                // Chain multiple commands: cmd /c ""<python>" ... && "<python>" ..."
                // Each cliCommand already starts with "-m semantic_harness..."
                // so we prepend the interpreter to each.
                var chained = string.Join(" && ", cliCommands.Select(c => $"\"{PythonExe}\" {c}"));
                fileName = "cmd";
                arguments = $"/c \"{chained}\"";
            }

            // DB persistence: insert run row (best-effort, non-blocking).
            try
            {
                await _runBll.InsertRunAsync(
                    runGuid: runId,
                    projectSlug: projectSlug,
                    mode: mode,
                    fromStage: null,
                    llmAugmented: false,
                    skipRuntimeProbe: false,
                    skipPrecheck: false,
                    skipSelfVerify: false);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[HarnessBLL.StartHarnessSubprocess] DB InsertRun FAILED (non-blocking) — " +
                    $"runId={runId}, error={ex.Message}");
            }

            var psi = new ProcessStartInfo
            {
                FileName = fileName,
                Arguments = arguments,
                WorkingDirectory = CmpRoot,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true,
            };
            psi.EnvironmentVariables["PYTHONPATH"] = Path.Combine(CmpRoot, "scripts");
            // P-Fix-GlobalLlmRateCoordinator (2026-09-10): shared LLM window —
            // see the comment at the first spawn site.
            psi.EnvironmentVariables["LLM_RATE_COORDINATION_FILE"] =
                Path.Combine(CmpRoot, ".state", "llm_rate_window.json");
            psi.EnvironmentVariables["HARNESS_SCRIPTS_DIR"] = CmpRoot;
            psi.EnvironmentVariables["HARNESS_RUN_GUID"] = runId;

            // Forward HARNESS_LOGIN_USER / HARNESS_LOGIN_PASSWORD to the subprocess
            // so Python's _get_backend_auth_headers() can log in via /User/Login
            // and acquire an ApiToken for authenticated API calls (e.g.
            // POST /TestCase/UpdateIntentHints).
            // Priority: parent env var > appsettings.json Harness:DefaultLogin*.
            var envLoginUser = Environment.GetEnvironmentVariable("HARNESS_LOGIN_USER");
            var cfgLoginUser = GlobalContext.Configuration?["Orchestrator:Harness:DefaultLoginUser"];
            var loginUser = envLoginUser ?? cfgLoginUser;
            var envLoginPassword = Environment.GetEnvironmentVariable("HARNESS_LOGIN_PASSWORD");
            var cfgLoginPassword = GlobalContext.Configuration?["Orchestrator:Harness:DefaultLoginPassword"];
            var loginPassword = envLoginPassword ?? cfgLoginPassword;
            LogHelper.Info(
                $"[HarnessBLL.StartHarnessSubprocess] HARNESS_LOGIN_USER — envVar={envLoginUser ?? "(null)"}, " +
                $"cfgValue={cfgLoginUser ?? "(null)"}, resolved={loginUser ?? "(null)"}");
            LogHelper.Info(
                $"[HarnessBLL.StartHarnessSubprocess] HARNESS_LOGIN_PASSWORD — envVar={(envLoginPassword != null ? "(set)" : "(null)")}, " +
                $"cfgValue={(cfgLoginPassword != null ? "(set)" : "(null)")}, resolved={(loginPassword != null ? "(set)" : "(null)")}");
            if (!string.IsNullOrEmpty(loginUser))
            {
                psi.EnvironmentVariables["HARNESS_LOGIN_USER"] = loginUser;
            }
            if (!string.IsNullOrEmpty(loginPassword))
            {
                psi.EnvironmentVariables["HARNESS_LOGIN_PASSWORD"] = loginPassword;
            }
            // Phase E realm-split fix (2026-09-21): platform credentials for
            // Python's backend-API auth (_get_backend_auth_headers) — the
            // /User/Login realm for DB Library reads, distinct from the SUT
            // app login above. Sourced from appsettings
            // Orchestrator:Harness:DefaultLogin*.
            var platSubUser = GlobalContext.Configuration?["Orchestrator:Harness:DefaultLoginUser"];
            var platSubPassword = GlobalContext.Configuration?["Orchestrator:Harness:DefaultLoginPassword"];
            if (!string.IsNullOrEmpty(platSubUser) && !string.IsNullOrEmpty(platSubPassword))
            {
                psi.EnvironmentVariables["HARNESS_PLATFORM_LOGIN_USER"] = platSubUser;
                psi.EnvironmentVariables["HARNESS_PLATFORM_LOGIN_PASSWORD"] = platSubPassword;
            }

            var dbConnStr = ResolveHarnessDbConnStr();
            if (!string.IsNullOrEmpty(dbConnStr))
            {
                psi.EnvironmentVariables["HARNESS_DB_CONN_STR"] = dbConnStr;
            }

            // Forward Azure OpenAI config (same as StartPipeline).
            var openAiBaseUrl = GlobalContext.Configuration?["Orchestrator:OpenAI:BaseUrl"];
            var openAiApiKey = GlobalContext.Configuration?["Orchestrator:OpenAI:ApiKey"];
            var openAiDeployment = GlobalContext.Configuration?["Orchestrator:OpenAI:DeploymentName"];
            var envEndpoint = Environment.GetEnvironmentVariable("AZURE_OPENAI_ENDPOINT");
            var envApiKey = Environment.GetEnvironmentVariable("AZURE_OPENAI_API_KEY");
            var envDeployment = Environment.GetEnvironmentVariable("AZURE_OPENAI_DEPLOYMENT");
            var finalEndpoint = !string.IsNullOrEmpty(envEndpoint) ? envEndpoint : openAiBaseUrl;
            var finalApiKey = !string.IsNullOrEmpty(envApiKey) ? envApiKey : openAiApiKey;
            var finalDeployment = !string.IsNullOrEmpty(envDeployment) ? envDeployment : openAiDeployment;
            if (!string.IsNullOrEmpty(finalEndpoint))
            {
                psi.EnvironmentVariables["AZURE_OPENAI_ENDPOINT"] = finalEndpoint;
            }
            if (!string.IsNullOrEmpty(finalApiKey))
            {
                psi.EnvironmentVariables["AZURE_OPENAI_API_KEY"] = finalApiKey;
            }
            if (!string.IsNullOrEmpty(finalDeployment))
            {
                psi.EnvironmentVariables["AZURE_OPENAI_DEPLOYMENT"] = finalDeployment;
            }

            // Resolve ProjectId for HARNESS_PROJECT_ID env var.
            try
            {
                var dbRun = await _runBll.GetRunAsync(runId);
                if (dbRun != null && dbRun.ProjectId > 0)
                {
                    psi.EnvironmentVariables["HARNESS_PROJECT_ID"] = dbRun.ProjectId.ToString();
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[HarnessBLL.StartHarnessSubprocess] Failed to resolve ProjectId (non-blocking) — " +
                    $"runId={runId}, error={ex.Message}");
            }

            var state = new HarnessRunState
            {
                RunId = runId,
                Project = projectSlug,
                Mode = mode,
                Status = "running",
                StartedAt = DateTime.UtcNow,
                Params = new HarnessStartParams { Project = projectSlug, Mode = mode },
            };

            try
            {
                var process = new Process { StartInfo = psi, EnableRaisingEvents = true };
                state.Process = process;

                process.OutputDataReceived += (s, e) =>
                {
                    if (e.Data != null)
                    {
                        AppendLog(runId, "stdout", e.Data);
                    }
                };
                process.ErrorDataReceived += (s, e) =>
                {
                    if (e.Data != null)
                    {
                        AppendLog(runId, "stderr", e.Data);
                    }
                };

                process.Start();
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();

                LogHelper.Info(
                    $"[HarnessBLL.StartHarnessSubprocess] subprocess started — runId={runId}, " +
                    $"pid={process.Id}, fileName={fileName}, args={arguments} " +
                    "(args exclude credentials; env vars passed separately)");

                // Update SubprocessPid in DB (best-effort).
                try
                {
                    await _runBll.UpdateSubprocessPidAsync(runId, process.Id);
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[HarnessBLL.StartHarnessSubprocess] DB UpdateSubprocessPid FAILED (non-blocking) — " +
                        $"runId={runId}, pid={process.Id}, error={ex.Message}");
                }

                // Exit handler — update status + DB.
                process.Exited += (s, e) =>
                {
                    var exitCode = process.ExitCode;
                    state.ExitCode = exitCode;
                    state.FinishedAt = DateTime.UtcNow;
                    state.Status = exitCode == 0 ? "success" : "failed";
                    AppendLog(runId, "stage", $"Pipeline exited with code {exitCode} — status: {state.Status}");

                    LogHelper.Info(
                        $"[HarnessBLL.StartHarnessSubprocess] subprocess exited — runId={runId}, " +
                        $"pid={process.Id}, exitCode={exitCode}, status={state.Status}, " +
                        $"durationSec={(state.FinishedAt.Value - state.StartedAt).TotalSeconds:F1}s");

                    try
                    {
                        _runBll.UpdateRunStatusAsync(runId, state.Status, exitCode, error: null)
                            .GetAwaiter().GetResult();
                    }
                    catch (Exception dbEx)
                    {
                        LogHelper.Warn(
                            $"[HarnessBLL.StartHarnessSubprocess] DB UpdateRunStatus FAILED (non-blocking) — " +
                            $"runId={runId}, status={state.Status}, error={dbEx.Message}");
                    }
                };

                _runs[runId] = state;
                LogHelper.Info(
                    $"[HarnessBLL.StartHarnessSubprocess] exit — runId={runId} registered, " +
                    "returning to caller (subprocess runs in background)");
                return runId;
            }
            catch (Exception ex)
            {
                state.Status = "failed";
                state.FinishedAt = DateTime.UtcNow;
                state.ExitCode = -1;
                state.Error = ex.Message;
                AppendLog(runId, "error", $"Failed to start subprocess: {ex.Message}");
                _runs[runId] = state;
                LogHelper.Error(
                    $"[HarnessBLL.StartHarnessSubprocess] subprocess start FAILED — runId={runId}, " +
                    $"error={ex.Message}");

                try
                {
                    await _runBll.UpdateRunStatusAsync(runId, "failed", -1, ex.Message);
                }
                catch (Exception dbEx)
                {
                    LogHelper.Warn(
                        $"[HarnessBLL.StartHarnessSubprocess] DB UpdateRunStatus (catch) FAILED — " +
                        $"runId={runId}, error={dbEx.Message}");
                }
                return runId;
            }
        }

        // ── Internal helpers ─────────────────────────────────────────────

        private static void AppendLog(string runId, string stream, string text)
        {
            if (!_runs.TryGetValue(runId, out var state)) return;

            // Detect stage transitions from log lines like "[Stage 1] source_probe..."
            // or "[Stage] source_probe — START".
            var stageMatch = System.Text.RegularExpressions.Regex.Match(
                text, @"\[Stage (\d+)(?:\.5)?\]\s+(\w+)");
            if (stageMatch.Success)
            {
                state.CurrentStage = $"Stage {stageMatch.Groups[1].Value}: {stageMatch.Groups[2].Value}";
            }

            state.Logs.Add(new HarnessLogLine
            {
                Ts = DateTime.UtcNow,
                Stream = stream,
                Text = text,
            });

            // Bounded buffer — drop oldest when over limit.
            while (state.Logs.Count > MaxLogLines)
            {
                state.Logs.RemoveAt(0);
            }
        }

        // P-Fix-CopyDrift: delegates to canonical ProjectService.NormalizeProjectName
        // (was a private copy of the simple slug rule).
        private static string NormalizeProjectName(string projectName)
            => ProjectService.NormalizeProjectName(projectName);

        // ── Auto-merge artifact management (spec §0.6.2) ──────────────────

        /// <summary>
        /// Revert AI artifacts (top-level `source: "llm"` entries) from the
        /// per-run output files of the specified run's project.
        ///
        /// Per spec §0.6.2 revert boundary:
        /// - Reverted: top-level array elements with `source: "llm"` in per-run
        ///   files (doc_rules.json, generated_cases_v2.json, etc.)
        /// - NOT reverted: downstream per-run files (L3 cases built from L1 rules
        ///   persist after L1 revert)
        /// - NOT reverted: data imported to external systems (DB rows unchanged)
        ///
        /// Returns a dict mapping filename → count of deleted LLM entries.
        /// </summary>
        public Dictionary<string, int> RevertArtifacts(string runId)
        {
            LogHelper.Info(
                $"[HarnessBLL.RevertArtifacts] enter — runId={runId}");
            if (!_runs.TryGetValue(runId, out var state))
            {
                LogHelper.Warn(
                    $"[HarnessBLL.RevertArtifacts] runId not found in registry — "
                    + $"runId={runId} (already cleaned up? never started?)");
                return new Dictionary<string, int>();
            }
            var projectSlug = state.Project;
            var outputDir = ResolveOutputDir(projectSlug);
            if (!Directory.Exists(outputDir))
            {
                LogHelper.Warn(
                    $"[HarnessBLL.RevertArtifacts] Output dir not found: {outputDir}");
                return new Dictionary<string, int>();
            }

            LogHelper.Info(
                $"[HarnessBLL.RevertArtifacts] delegating to Python — "
                + $"runId={runId}, project={projectSlug}, outputDir={outputDir}");
            // Delegate to Python auto_merge_manager.revert_llm_artifacts via CLI.
            // This keeps the revert logic in one place (Python) and reuses the
            // source-tag deletion semantics tested by unit tests.
            var result = RunPythonCli(
                $"from semantic_harness._00_common.auto_merge_manager import revert_llm_artifacts; "
                + $"import json; from pathlib import Path; "
                + $"print(json.dumps(revert_llm_artifacts(Path({JsonEscape(outputDir)}))))",
                projectSlug);
            try
            {
                var parsed = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, int>>(result ?? "{}");
                AppendLog(runId, "stage", $"[RevertArtifacts] Deleted LLM entries: {string.Join(", ", parsed.Select(kv => $"{kv.Key}={kv.Value}"))}");
                LogHelper.Info(
                    $"[HarnessBLL.RevertArtifacts] exit — runId={runId}, "
                    + $"deleted={string.Join(",", parsed.Select(kv => $"{kv.Key}={kv.Value}"))}, "
                    + $"total={parsed.Values.Sum()}");
                return parsed ?? new Dictionary<string, int>();
            }
            catch (Exception ex)
            {
                AppendLog(runId, "error", $"[RevertArtifacts] Failed to parse Python output: {ex.Message}");
                LogHelper.Error(
                    $"[HarnessBLL.RevertArtifacts] FAILED to parse Python output — "
                    + $"runId={runId}, error={ex.Message}, rawOutput={result?.Substring(0, Math.Min(200, result?.Length ?? 0))}");
                return new Dictionary<string, int>();
            }
        }

        /// <summary>
        /// Count LLM artifacts per per-run file (for "AI Enhanced" badge tooltip).
        /// </summary>
        public Dictionary<string, int> CountLlmArtifacts(string runId)
        {
            if (!_runs.TryGetValue(runId, out var state)) return new Dictionary<string, int>();
            var outputDir = ResolveOutputDir(state.Project);
            if (!Directory.Exists(outputDir)) return new Dictionary<string, int>();
            var result = RunPythonCli(
                $"from semantic_harness._00_common.auto_merge_manager import count_llm_artifacts; "
                + $"import json; from pathlib import Path; "
                + $"print(json.dumps(count_llm_artifacts(Path({JsonEscape(outputDir)}))))",
                state.Project);
            try
            {
                return System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, int>>(result ?? "{}")
                       ?? new Dictionary<string, int>();
            }
            catch
            {
                return new Dictionary<string, int>();
            }
        }

        // ── Quarantine management (spec §0.6.3) ──────────────────────────

        /// <summary>
        /// spec: harness-business-content-persist-to-db Task 7
        /// Build env vars for quarantine Python CLI calls. Resolves project_id
        /// from projectSlug and returns a dict with HARNESS_PROJECT_ID set.
        /// The Python side (quarantine_manager.py) reads this env var to
        /// write audit-state truth to HarnessQuarantineSuggestionEntity.
        /// Returns null if project_id cannot be resolved (Python side will
        /// skip DB writes with a warning — non-blocking).
        /// </summary>
        private IDictionary<string, string> BuildQuarantineEnv(string projectSlug)
        {
            try
            {
                var projectId = _runBll.ResolveProjectIdAsync(projectSlug).GetAwaiter().GetResult();
                if (projectId > 0)
                {
                    return new Dictionary<string, string>
                    {
                        { "HARNESS_PROJECT_ID", projectId.ToString() }
                    };
                }
                LogHelper.Warn(
                    $"[HarnessBLL.BuildQuarantineEnv] projectId=0 for slug='{projectSlug}' "
                    + "(no matching ProjectEntity — DB dual-write will be skipped on Python side)");
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[HarnessBLL.BuildQuarantineEnv] FAILED for slug='{projectSlug}' "
                    + $"(non-blocking): {ex.Message}");
            }
            return null;
        }

        /// <summary>
        /// List all quarantine suggestions for a project (any status).
        ///
        /// spec: harness-business-content-persist-to-db Task 7
        /// DB-first read order:
        ///   1. DB HarnessQuarantineSuggestionEntity (ListByProjectAsync) — primary.
        ///   2. Local _quarantine/*.json via Python CLI — fallback when DB miss
        ///      (suggestions created before DB-write feature shipped, or DB
        ///      write failed but local file write succeeded).
        /// The returned JSON has the same snake_case shape as the Python-side
        /// list_suggestions() so the frontend doesn't need to know the source.
        /// </summary>
        public string ListQuarantineSuggestions(string projectSlug)
        {
            // ── Primary: DB ──
            try
            {
                var projectId = _runBll.ResolveProjectIdAsync(projectSlug).GetAwaiter().GetResult();
                if (projectId > 0)
                {
                    var dbList = _quarantineService.ListByProjectAsync(projectId).GetAwaiter().GetResult();
                    if (dbList != null && dbList.Count > 0)
                    {
                        // Project DB entity → snake_case JSON (matches Python list_suggestions shape)
                        var mapped = dbList.Select(e => new
                        {
                            id = e.SuggestionId ?? "",
                            source_case_id = e.SourceCaseId ?? "",
                            canonical_file = e.CanonicalFile ?? "",
                            proposed_diff = e.ProposedDiff ?? "",
                            proposed_content = e.ProposedContent ?? "",
                            llm_suggestion_text = e.LlmSuggestionText ?? "",
                            confidence = e.Confidence,
                            created_time = e.CreatedTime.ToString("yyyyMMdd-HHmmss"),
                            created_epoch = new DateTimeOffset(e.CreatedTime).ToUnixTimeSeconds(),
                            status = e.Status ?? "pending",
                            validated_count = e.ValidatedCount,
                            reviewer = e.Reviewer ?? "",
                            comment = e.Comment ?? "",
                            promoted_time = e.PromotedTime?.ToString("yyyyMMdd-HHmmss"),
                            _source = "db"
                        }).ToList();
                        var json = System.Text.Json.JsonSerializer.Serialize(mapped);
                        LogHelper.Info(
                            $"[HarnessBLL.ListQuarantineSuggestions] DB hit — project={projectSlug}, "
                            + $"count={dbList.Count}");
                        return json;
                    }
                    LogHelper.Info(
                        $"[HarnessBLL.ListQuarantineSuggestions] DB miss — project={projectSlug}, "
                        + "falling back to local _quarantine/*.json (suggestions may have been "
                        + "created before DB-write feature shipped)");
                }
            }
            catch (Exception dbEx)
            {
                LogHelper.Warn(
                    $"[HarnessBLL.ListQuarantineSuggestions] DB read FAILED — "
                    + $"project={projectSlug}, error={dbEx.Message}. Falling back to Python CLI.");
            }

            // ── Fallback: Python CLI (local JSON files) ──
            var notesDir = ResolveNotesDir(projectSlug);
            var result = RunPythonCli(
                $"from semantic_harness._00_common.quarantine_manager import list_suggestions; "
                + $"import json; from pathlib import Path; "
                + $"print(json.dumps(list_suggestions(Path({JsonEscape(notesDir)})), default=str))",
                projectSlug);
            return result ?? "[]";
        }

        /// <summary>
        /// Approve a quarantine suggestion (status -> approved, validated_count=0).
        ///
        /// spec: harness-business-content-persist-to-db Task 7
        /// Dual-write strategy:
        ///   1. Python CLI updates local JSON + writes DB (via HARNESS_PROJECT_ID env var)
        ///   2. C# side ALSO writes DB (ensures DB is truth even if Python DB write failed)
        ///   3. If Python CLI returns 'OK', C# DB write is a redundant safety net
        ///   4. If Python CLI returns 'NOT_FOUND' but DB has the row, we still update DB
        /// Non-blocking: DB write failures only log warnings.
        /// </summary>
        public bool ApproveSuggestion(string projectSlug, string suggestionId, string reviewer = "", string comment = "")
        {
            LogHelper.Info(
                $"[HarnessBLL.ApproveSuggestion] enter — project={projectSlug}, "
                + $"suggestionId={suggestionId}, reviewer={(string.IsNullOrEmpty(reviewer) ? "(anonymous)" : reviewer)}");
            var notesDir = ResolveNotesDir(projectSlug);
            var extraEnv = BuildQuarantineEnv(projectSlug);
            var result = RunPythonCli(
                $"from semantic_harness._00_common.quarantine_manager import update_suggestion_status; "
                + $"from pathlib import Path; "
                + $"print('OK' if update_suggestion_status(Path({JsonEscape(notesDir)}), {JsonEscape(suggestionId)}, "
                + $"new_status='approved', reviewer={JsonEscape(reviewer)}, comment={JsonEscape(comment)}) else 'NOT_FOUND')",
                projectSlug, extraEnv);
            var ok = (result?.Trim() ?? "") == "OK";

            // C# DB dual-write — safety net. Even if Python CLI returned OK,
            // we update DB here to ensure DB is the audit-state truth (Python
            // may have skipped DB write if HARNESS_PROJECT_ID was not injected
            // or DB connection failed).
            try
            {
                var dbOk = _quarantineService.UpdateStatusAsync(
                    suggestionId, "approved", reviewer, comment,
                    resetValidatedCount: false).GetAwaiter().GetResult();
                LogHelper.Info(
                    $"[HarnessBLL.ApproveSuggestion] DB UpdateStatus — suggestionId={suggestionId}, "
                    + $"dbOk={dbOk} (false = row not found in DB — may have been created before DB-write feature)");
            }
            catch (Exception dbEx)
            {
                LogHelper.Warn(
                    $"[HarnessBLL.ApproveSuggestion] DB UpdateStatus FAILED (non-blocking) — "
                    + $"suggestionId={suggestionId}, error={dbEx.Message}. Local JSON updated by Python CLI.");
            }

            LogHelper.Info(
                $"[HarnessBLL.ApproveSuggestion] exit — project={projectSlug}, "
                + $"suggestionId={suggestionId}, result={result?.Trim() ?? "(empty)"}, ok={ok} "
                + "(if ok=true: status=approved, validated_count=0, awaiting 3 successful runs)");
            return ok;
        }

        /// <summary>
        /// Reject a quarantine suggestion (status -> rejected, validated_count reset to 0).
        ///
        /// spec: harness-business-content-persist-to-db Task 7
        /// Same dual-write strategy as ApproveSuggestion, but with
        /// reset_validated_count=true (rejection resets the counter so the
        /// suggestion cannot accidentally promote later).
        /// </summary>
        public bool RejectSuggestion(string projectSlug, string suggestionId, string reviewer = "", string comment = "")
        {
            LogHelper.Info(
                $"[HarnessBLL.RejectSuggestion] enter — project={projectSlug}, "
                + $"suggestionId={suggestionId}, reviewer={(string.IsNullOrEmpty(reviewer) ? "(anonymous)" : reviewer)}");
            var notesDir = ResolveNotesDir(projectSlug);
            var extraEnv = BuildQuarantineEnv(projectSlug);
            var result = RunPythonCli(
                $"from semantic_harness._00_common.quarantine_manager import update_suggestion_status; "
                + $"from pathlib import Path; "
                + $"print('OK' if update_suggestion_status(Path({JsonEscape(notesDir)}), {JsonEscape(suggestionId)}, "
                + $"new_status='rejected', reviewer={JsonEscape(reviewer)}, comment={JsonEscape(comment)}) else 'NOT_FOUND')",
                projectSlug, extraEnv);
            var ok = (result?.Trim() ?? "") == "OK";

            // C# DB dual-write — reset validated_count on rejection.
            try
            {
                var dbOk = _quarantineService.UpdateStatusAsync(
                    suggestionId, "rejected", reviewer, comment,
                    resetValidatedCount: true).GetAwaiter().GetResult();
                LogHelper.Info(
                    $"[HarnessBLL.RejectSuggestion] DB UpdateStatus — suggestionId={suggestionId}, "
                    + $"dbOk={dbOk}, reset_validated_count=true");
            }
            catch (Exception dbEx)
            {
                LogHelper.Warn(
                    $"[HarnessBLL.RejectSuggestion] DB UpdateStatus FAILED (non-blocking) — "
                    + $"suggestionId={suggestionId}, error={dbEx.Message}. Local JSON updated by Python CLI.");
            }

            LogHelper.Info(
                $"[HarnessBLL.RejectSuggestion] exit — project={projectSlug}, "
                + $"suggestionId={suggestionId}, result={result?.Trim() ?? "(empty)"}, ok={ok} "
                + "(if ok=true: status=rejected, validated_count=0, cannot accidentally promote)");
            return ok;
        }

        /// <summary>
        /// Auto-promote approved suggestions with validated_count >= 3.
        /// Called at StartPipeline entry (BEFORE subprocess starts) per
        /// spec §0.6.3 promote trigger. Non-blocking — failures only log warnings.
        ///
        /// <summary>
        /// Theme 3 Cure (spec cure-framework-bugs-root-cause-plan Task 6):
        /// Seed the default AgentAccountSecret for the project's default
        /// Environment with the pipeline's real login credentials. This
        /// ensures case EXECUTION (OrchestratorEngine → MCP login) uses the
        /// same credentials the user provided at pipeline start — not the
        /// placeholder INVALID!@#$ that caused 3 cases to fail.
        ///
        /// Behavior:
        /// - Find the project's default Environment (IsDefault=true)
        /// - Find or create the default AgentAccountSecret for that Environment
        /// - If AccountName is a placeholder (empty / INVALID / contains
        ///   !@#$) → overwrite with the provided real credentials
        /// - If AccountName is already real → leave alone (don't clobber
        ///   user-configured per-role accounts)
        /// </summary>
        private async Task SeedDefaultAccountSecretAsync(
            long projectId, string loginUsername, string loginPassword)
        {
            var environmentBll = new EnvironmentBLL();
            var accountSecretBll = new AgentAccountSecretBLL();

            // 1. Find the project's default Environment
            var envListResult = await environmentBll.GetList(
                new EnvironmentListParam { ProjectId = projectId.ToString() });
            if (envListResult?.Data == null || envListResult.Data.Count == 0)
            {
                LogHelper.Info(
                    $"[SeedAccountSecret] No environments found for ProjectId={projectId} "
                    + "— skipping seed (user must create an Environment first)");
                return;
            }

            var defaultEnv = envListResult.Data.FirstOrDefault(e => e.IsDefault == true)
                ?? envListResult.Data[0]; // fallback to first env if no default flagged

            // 2. Find the default AgentAccountSecret for that Environment
            var secretListResult = await accountSecretBll.GetList(
                new AgentAccountSecretListParam { EnvironmentId = defaultEnv.Id });
            var existingSecret = secretListResult?.Data?
                .FirstOrDefault(s => s.IsDefault == true)
                ?? secretListResult?.Data?.FirstOrDefault();

            // 3. Check if the existing AccountName is a placeholder
            var currentName = existingSecret?.AccountName ?? "";
            var isPlaceholder = string.IsNullOrWhiteSpace(currentName)
                || currentName.IndexOf("INVALID", StringComparison.OrdinalIgnoreCase) >= 0
                || currentName.IndexOf("PLACEHOLDER", StringComparison.OrdinalIgnoreCase) >= 0
                || currentName.IndexOf("TEST_USER", StringComparison.OrdinalIgnoreCase) >= 0
                || currentName.IndexOf("DUMMY", StringComparison.OrdinalIgnoreCase) >= 0
                || currentName.IndexOf("CHANGEME", StringComparison.OrdinalIgnoreCase) >= 0
                || currentName.IndexOf("!@#$", StringComparison.Ordinal) >= 0
                || currentName.Equals("TODO", StringComparison.OrdinalIgnoreCase);

            if (existingSecret != null && !isPlaceholder)
            {
                LogHelper.Info(
                    $"[SeedAccountSecret] Default account already has real credentials "
                    + $"(AccountName='{currentName}') — not overwriting (preserve user config)");
                return;
            }

            // 4. Upsert with real credentials
            if (existingSecret == null)
            {
                // Create new default AgentAccountSecret
                var newSecret = new AgentAccountSecretEntity
                {
                    AccountName = loginUsername,
                    Secret = loginPassword,
                    EnvironmentId = defaultEnv.Id,
                    IsDefault = true,
                    HomePageURL = defaultEnv.HomePageURL,
                    Description = "Auto-seeded from Harness pipeline login credentials"
                };
                await accountSecretBll.SaveForm(newSecret);
                LogHelper.Info(
                    $"[SeedAccountSecret] Created default AgentAccountSecret for "
                    + $"EnvironmentId={defaultEnv.Id}, AccountName='{loginUsername}' "
                    + $"(ProjectId={projectId})");
            }
            else
            {
                // Overwrite placeholder credentials with real ones
                existingSecret.AccountName = loginUsername;
                existingSecret.Secret = loginPassword;
                if (existingSecret.IsDefault == null)
                {
                    existingSecret.IsDefault = true;
                }
                await accountSecretBll.SaveForm(existingSecret);
                LogHelper.Info(
                    $"[SeedAccountSecret] Updated placeholder AgentAccountSecret "
                    + $"(was '{currentName}') → '{loginUsername}' for "
                    + $"EnvironmentId={defaultEnv.Id} (ProjectId={projectId})");
            }
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db Task 7
        /// DB-first read: promote-ready suggestions are read from DB
        /// (ListPromoteReadyAsync). Local JSON files are only read as a
        /// fallback when DB has no rows (suggestions created before
        /// DB-write feature shipped).
        /// </summary>
        private void PromoteReadyQuarantineSuggestions(string projectSlug)
        {
            var notesDir = ResolveNotesDir(projectSlug);
            if (!Directory.Exists(notesDir))
            {
                LogHelper.Info(
                    $"[L7-Promote] No notes dir for project '{projectSlug}' "
                    + "(dir does not exist) — skipping promote trigger");
                return;
            }

            // ── DB-first: read promote-ready suggestions from DB ──
            List<HarnessQuarantineSuggestionEntity> dbReadyList = null;
            try
            {
                var projectId = _runBll.ResolveProjectIdAsync(projectSlug).GetAwaiter().GetResult();
                if (projectId > 0)
                {
                    dbReadyList = _quarantineService.ListPromoteReadyAsync(projectId).GetAwaiter().GetResult();
                    LogHelper.Info(
                        $"[L7-Promote] DB ListPromoteReady — project={projectSlug}, "
                        + $"projectId={projectId}, count={dbReadyList?.Count ?? 0}");
                }
            }
            catch (Exception dbEx)
            {
                LogHelper.Warn(
                    $"[L7-Promote] DB ListPromoteReady FAILED (non-blocking) — "
                    + $"project={projectSlug}, error={dbEx.Message}. Falling back to Python CLI.");
            }

            // ── Fallback: Python CLI (local JSON files) when DB has no rows ──
            if (dbReadyList == null || dbReadyList.Count == 0)
            {
                var readyList = RunPythonCli(
                    $"from semantic_harness._00_common.quarantine_manager import get_promote_ready_suggestions; "
                    + $"import json; from pathlib import Path; "
                    + $"print(json.dumps(get_promote_ready_suggestions(Path({JsonEscape(notesDir)})), default=str))",
                    projectSlug);
                if (string.IsNullOrWhiteSpace(readyList) || readyList.Trim() == "[]")
                {
                    LogHelper.Info(
                        $"[L7-Promote] No promote-ready suggestions for project '{projectSlug}' "
                        + "(none with status=approved AND validated_count>=3 in DB or local files)");
                    return;
                }
                PromoteReadyFromPythonJson(projectSlug, notesDir, readyList);
                return;
            }

            // ── Promote from DB list ──
            LogHelper.Info(
                $"[L7-Promote] Processing {dbReadyList.Count} suggestion(s) from DB for project '{projectSlug}'");
            var extraEnv = BuildQuarantineEnv(projectSlug);
            foreach (var s in dbReadyList)
            {
                PromoteSingleSuggestion(projectSlug, notesDir, s.SuggestionId, s.CanonicalFile,
                    s.ProposedDiff, extraEnv);
            }
        }

        /// <summary>
        /// Promote-ready suggestions from Python CLI JSON (fallback path).
        /// Parses the JSON list and calls PromoteSingleSuggestion for each.
        /// </summary>
        private void PromoteReadyFromPythonJson(string projectSlug, string notesDir, string readyListJson)
        {
            LogHelper.Info(
                $"[L7-Promote] Found promote-ready suggestions (local files) — project={projectSlug}, "
                + $"payloadBytes={readyListJson.Length}");
            try
            {
                var suggestions = System.Text.Json.JsonSerializer.Deserialize<List<Dictionary<string, object>>>(readyListJson ?? "[]")
                                   ?? new List<Dictionary<string, object>>();
                LogHelper.Info(
                    $"[L7-Promote] Processing {suggestions.Count} suggestion(s) for project '{projectSlug}'");
                var extraEnv = BuildQuarantineEnv(projectSlug);
                foreach (var s in suggestions)
                {
                    var suggestionId = s.TryGetValue("id", out var idObj) ? idObj?.ToString() ?? "" : "";
                    var canonicalFile = s.TryGetValue("canonical_file", out var cfObj) ? cfObj?.ToString() ?? "" : "";
                    var proposedDiff = s.TryGetValue("proposed_diff", out var pdObj) ? pdObj?.ToString() ?? "" : "";
                    PromoteSingleSuggestion(projectSlug, notesDir, suggestionId, canonicalFile, proposedDiff, extraEnv);
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[L7-Promote] Failed to process promote-ready suggestions from JSON: {ex.Message}");
            }
        }

        /// <summary>
        /// Promote a single suggestion: git apply + git commit + mark_promoted
        /// (Python CLI for local file move + DB dual-write) + C# DB mark_promoted.
        /// </summary>
        private void PromoteSingleSuggestion(
            string projectSlug, string notesDir, string suggestionId,
            string canonicalFile, string proposedDiff,
            IDictionary<string, string> extraEnv)
        {
            if (string.IsNullOrEmpty(suggestionId) || string.IsNullOrEmpty(proposedDiff))
            {
                LogHelper.Warn(
                    $"[L7-Promote] Skipping suggestion with missing id or diff — "
                    + $"id='{suggestionId}', canonicalFile='{canonicalFile}', "
                    + $"diffLen={proposedDiff?.Length ?? 0}");
                return;
            }

            LogHelper.Info(
                $"[L7-Promote] Promoting suggestion {suggestionId} — "
                + $"canonicalFile={canonicalFile}, diffBytes={proposedDiff.Length}, "
                + $"canonicalPath={ResolveCanonicalPath(projectSlug, canonicalFile)}");

            // Apply the diff via git apply, then commit.
            var canonicalPath = ResolveCanonicalPath(projectSlug, canonicalFile);
            var gitResult = RunGitCommand($"apply --3way", proposedDiff, canonicalPath);
            if (!gitResult.success)
            {
                LogHelper.Warn(
                    $"[L7-Promote] git apply failed for suggestion {suggestionId} — "
                    + $"canonicalPath={canonicalPath}, stderr={gitResult.stderr}, "
                    + $"stdout={gitResult.stdout}");
                return;
            }
            LogHelper.Info(
                $"[L7-Promote] git apply succeeded — suggestion={suggestionId}, "
                + $"canonicalPath={canonicalPath}");

            var commitResult = RunGitCommand(
                $"commit -m \"auto-promote L7 suggestion {suggestionId} (3/3 validation passed)\" -- {canonicalPath}",
                "", canonicalPath);
            if (!commitResult.success)
            {
                LogHelper.Warn(
                    $"[L7-Promote] git commit failed for suggestion {suggestionId} — "
                    + $"canonicalPath={canonicalPath}, stderr={commitResult.stderr}, "
                    + $"stdout={commitResult.stdout}");
                return;
            }
            LogHelper.Info(
                $"[L7-Promote] git commit succeeded — suggestion={suggestionId}");

            // Mark the quarantine file as promoted (move to _promoted/) + DB dual-write
            var shaResult = RunGitCommand("rev-parse HEAD", "", canonicalPath);
            var commitSha = shaResult.success ? shaResult.stdout.Trim() : "";
            RunPythonCli(
                $"from semantic_harness._00_common.quarantine_manager import mark_promoted; "
                + $"from pathlib import Path; "
                + $"mark_promoted(Path({JsonEscape(notesDir)}), {JsonEscape(suggestionId)}, git_commit_sha={JsonEscape(commitSha)})",
                projectSlug, extraEnv);

            // C# DB dual-write — mark promoted in DB (safety net for Python DB write failure)
            try
            {
                var dbOk = _quarantineService.MarkPromotedAsync(suggestionId, commitSha).GetAwaiter().GetResult();
                LogHelper.Info(
                    $"[L7-Promote] DB MarkPromoted — suggestionId={suggestionId}, dbOk={dbOk}");
            }
            catch (Exception dbEx)
            {
                LogHelper.Warn(
                    $"[L7-Promote] DB MarkPromoted FAILED (non-blocking) — "
                    + $"suggestionId={suggestionId}, error={dbEx.Message}. Local file archived by Python CLI.");
            }

            LogHelper.Info($"[L7-Promote] Suggestion {suggestionId} promoted to canonical ({canonicalFile}) — git_commit={commitSha}");
        }

        /// <summary>
        /// Increment validated_count for all approved quarantine suggestions
        /// after a successful pipeline run (exit code 0). Per spec §0.6.3:
        /// "A successful execution is defined as a pipeline run that completes
        /// with exit code 0."
        ///
        /// spec: harness-business-content-persist-to-db Task 7
        /// Dual-write: Python CLI (local JSON + DB via HARNESS_PROJECT_ID env var)
        /// + C# DB increment for each suggestion returned by Python CLI.
        /// The C# DB increment is a safety net — if Python DB write was
        /// skipped (env var missing), C# ensures DB stays in sync.
        /// </summary>
        private void IncrementQuarantineValidatedCount(string projectSlug)
        {
            LogHelper.Info(
                $"[HarnessBLL.IncrementQuarantineValidatedCount] enter — project={projectSlug}");
            var notesDir = ResolveNotesDir(projectSlug);
            if (!Directory.Exists(notesDir))
            {
                LogHelper.Info(
                    $"[HarnessBLL.IncrementQuarantineValidatedCount] No notes dir for project "
                    + $"'{projectSlug}' — nothing to increment (no quarantine suggestions yet)");
                return;
            }

            var extraEnv = BuildQuarantineEnv(projectSlug);
            var result = RunPythonCli(
                $"from semantic_harness._00_common.quarantine_manager import increment_validated_count; "
                + $"import json; from pathlib import Path; "
                + $"print(json.dumps(increment_validated_count(Path({JsonEscape(notesDir)}))))",
                projectSlug, extraEnv);
            if (!string.IsNullOrWhiteSpace(result) && result.Trim() != "[]")
            {
                LogHelper.Info(
                    $"[L7-Quarantine] Incremented validated_count for {result} suggestions in project {projectSlug}");

                // C# DB dual-write — increment validated_count in DB for each suggestion
                // returned by Python CLI. This is a safety net: if Python DB write was
                // skipped (env var missing) or failed, C# ensures DB stays in sync.
                try
                {
                    var incrementedIds = System.Text.Json.JsonSerializer.Deserialize<List<string>>(result ?? "[]")
                                          ?? new List<string>();
                    foreach (var sid in incrementedIds)
                    {
                        if (string.IsNullOrEmpty(sid)) continue;
                        try
                        {
                            var newCount = _quarantineService.IncrementValidatedCountAsync(sid).GetAwaiter().GetResult();
                            LogHelper.Info(
                                $"[L7-Quarantine] DB IncrementValidatedCount — suggestionId={sid}, "
                                + $"newCount={newCount} (-1 = not found / not approved / at threshold)");
                        }
                        catch (Exception dbEx)
                        {
                            LogHelper.Warn(
                                $"[L7-Quarantine] DB IncrementValidatedCount FAILED (non-blocking) — "
                                + $"suggestionId={sid}, error={dbEx.Message}. Local JSON updated by Python CLI.");
                        }
                    }
                }
                catch (Exception parseEx)
                {
                    LogHelper.Warn(
                        $"[L7-Quarantine] Failed to parse Python CLI result for DB dual-write — "
                        + $"result='{result}', error={parseEx.Message}");
                }
            }
            else
            {
                LogHelper.Info(
                    $"[HarnessBLL.IncrementQuarantineValidatedCount] No approved suggestions to "
                    + $"increment — project={projectSlug} (either no suggestions exist, or all "
                    + "approved ones already at threshold=3)");
            }
        }

        // ── Archive history (spec §0.6.6) ────────────────────────────────

        /// <summary>
        /// List archived versions of all per-run files for a project.
        /// Returns JSON string (the caller — API controller — passes it to the frontend).
        /// </summary>
        public string ListArtifactHistory(string projectSlug)
        {
            var notesDir = ResolveNotesDir(projectSlug);
            var outputDir = ResolveOutputDir(projectSlug);
            var result = RunPythonCli(
                $"from semantic_harness._00_common.archive_manager import build_history_listing; "
                + $"import json; from pathlib import Path; "
                + $"print(json.dumps(build_history_listing(Path({JsonEscape(notesDir)}), Path({JsonEscape(outputDir)})), default=str))",
                projectSlug);
            return result ?? "{}";
        }

        /// <summary>Read a specific archived JSON file (returns parsed content as string).</summary>
        public string ReadArchivedFile(string projectSlug, string archiveFilename)
        {
            var notesDir = ResolveNotesDir(projectSlug);
            var archivePath = Path.Combine(notesDir, "harness", "_archive", archiveFilename);
            if (!File.Exists(archivePath)) return "{}";
            try
            {
                return File.ReadAllText(archivePath);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[HarnessBLL.ReadArchivedFile] Failed to read {archivePath}: {ex.Message}");
                return "{}";
            }
        }

        // ── Path resolution helpers ──────────────────────────────────────

        private static string ResolveNotesDir(string projectSlug)
            => Path.Combine(CmpRoot, "notes", projectSlug);

        private static string ResolveOutputDir(string projectSlug)
            => Path.Combine(ResolveNotesDir(projectSlug), "harness");

        /// <summary>
        /// spec: harness-console-ux-fixes Task 9 + audit-harness-cleanup-and-replan-case-gen Part 1
        ///
        /// Delete intermediate JSON files under notes/{project}/harness/ for
        /// a clean restart. Only per-run intermediate outputs that the
        /// pipeline regenerates on the next run are removed — canonical
        /// files, preserved directories, and ALL DB records are untouched.
        ///
        /// DELETED — 11 categories of local intermediate JSON files:
        ///   1. stage_funnel.json
        ///   2. pipeline_run_report.json
        ///   3. pipeline_run_report.txt
        ///   4. auto_heal_*.json
        ///   5. coverage_gap_*.json
        ///   6. dry_run_*.json
        ///   7. supervision_*.json
        ///   8. consistency_audit_*.json
        ///   9. failure_classification_report.json
        ///  10. test_points.json
        ///  11. runtime_dom_inventory.json
        ///
        /// PRESERVED — Canonical files (pipeline inputs, not outputs;
        /// deleting them would lose human-curated semantics):
        ///   - ontology.yaml
        ///   - intent_hints.json
        ///
        /// PRESERVED — Directories:
        ///   - _quarantine/        (L7 isolation suggestions)
        ///   - _promoted/          (promoted canonical patches)
        ///   - templates/*.py.tpl  (execution templates — MCP needs these
        ///                           to generate Playwright code)
        ///
        /// DB rows are NEVER deleted — only intermediate JSON files in
        /// notes/{project}/harness/ are removed. The following DB records
        /// are all preserved (this method contains NO DeleteByProjectId /
        /// DB write calls):
        ///   - IntentHint
        ///   - TestCase
        ///   - TestCaseRunHistory
        ///   - DebugInfo
        ///   - CapabilityGap
        ///   - ElementAliasDatabase (EAD)
        ///
        /// Returns a DTO with `cleared` (list of deleted file names) and
        /// `skipped` (list of "fileName (errorMessage)" for files that
        /// could not be deleted, e.g. locked by another process).
        /// </summary>
        public object CleanProjectArtifacts(string projectSlug)
        {
            var cleared = new List<string>();
            var skipped = new List<string>();

            // Reuse the existing ResolveOutputDir helper — same path
            // resolution as RevertArtifacts / ListArtifactHistory so the
            // cleanup targets exactly the directory the pipeline writes to.
            var notesDir = ResolveOutputDir(projectSlug);
            if (!Directory.Exists(notesDir))
            {
                LogHelper.Info(
                    $"[HarnessBLL.CleanProjectArtifacts] notes dir not found — "
                    + $"project={projectSlug}, dir={notesDir} (nothing to clean)");
                return new { cleared, skipped, message = $"notes dir not found: {notesDir}" };
            }

            // Intermediate JSON files to delete. These are per-run outputs
            // regenerated by the pipeline — safe to delete for a clean
            // restart. Canonical files (ontology.yaml, intent_hints.json)
            // and _quarantine/ / _promoted/ directories are NOT in this
            // list and are preserved.
            var patterns = new[]
            {
                "stage_funnel.json",
                "pipeline_run_report.json",
                "pipeline_run_report.txt",
                "auto_heal_*.json",
                "coverage_gap_*.json",
                "dry_run_*.json",
                "supervision_*.json",
                "consistency_audit_*.json",
                "failure_classification_report.json",
                "test_points.json",
                "runtime_dom_inventory.json",
            };

            foreach (var pattern in patterns)
            {
                foreach (var file in Directory.GetFiles(notesDir, pattern))
                {
                    try
                    {
                        File.Delete(file);
                        cleared.Add(Path.GetFileName(file));
                    }
                    catch (Exception ex)
                    {
                        skipped.Add($"{Path.GetFileName(file)} ({ex.Message})");
                    }
                }
            }

            // Canonical files / directories preserved (documented but not
            // deleted): ontology.yaml, intent_hints.json, _quarantine/,
            // _promoted/, templates/*.py.tpl. The caller can verify these
            // still exist after cleanup as a sanity check.

            LogHelper.Info(
                $"[HarnessBLL.CleanProjectArtifacts] project={projectSlug}, "
                + $"cleared={cleared.Count}, skipped={skipped.Count}");
            return new { cleared, skipped };
        }

        private static string ResolveCanonicalPath(string projectSlug, string canonicalFile)
        {
            // canonical_file may be "harness/ontology.yaml" or "ontology.yaml" —
            // resolve relative to project notes dir.
            if (string.IsNullOrEmpty(canonicalFile)) return "";
            return Path.IsPathRooted(canonicalFile)
                ? canonicalFile
                : Path.Combine(ResolveNotesDir(projectSlug), canonicalFile.Replace('/', Path.DirectorySeparatorChar));
        }

        // ── Python CLI helper ────────────────────────────────────────────
        // Runs a one-liner Python script (via `python -c`) and captures stdout.
        // Used to delegate to the Python modules (auto_merge_manager,
        // quarantine_manager, archive_manager) so the logic stays in Python
        // and is unit-testable there.

        private static string RunPythonCli(string scriptBody, string projectSlug,
            IDictionary<string, string> extraEnv = null)
        {
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = PythonExe,
                    Arguments = $"-c \"{scriptBody.Replace("\"", "\\\"")}\"",
                    WorkingDirectory = CmpRoot,
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    CreateNoWindow = true,
                };
                psi.EnvironmentVariables["PYTHONPATH"] = Path.Combine(CmpRoot, "scripts");
                // spec: harness-business-content-persist-to-db Task 7
                // Inject extra env vars (e.g. HARNESS_PROJECT_ID for quarantine
                // dual-write). The Python side (quarantine_manager.py) reads
                // HARNESS_PROJECT_ID to write audit-state truth to DB.
                if (extraEnv != null)
                {
                    foreach (var kv in extraEnv)
                    {
                        psi.EnvironmentVariables[kv.Key] = kv.Value ?? "";
                    }
                }
                using (var proc = Process.Start(psi))
                {
                    if (proc == null) return "";
                    var stdout = proc.StandardOutput.ReadToEnd();
                    var stderr = proc.StandardError.ReadToEnd();
                    proc.WaitForExit(timeout: TimeSpan.FromSeconds(30));
                    if (!string.IsNullOrWhiteSpace(stderr))
                    {
                        LogHelper.Warn($"[HarnessBLL.RunPythonCli] stderr: {stderr}");
                    }
                    return stdout.Trim();
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[HarnessBLL.RunPythonCli] Failed: {ex.Message}");
                return "";
            }
        }

        private static (bool success, string stdout, string stderr) RunGitCommand(
            string gitArgs, string stdinContent, string workingDir)
        {
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = "git",
                    Arguments = gitArgs,
                    WorkingDirectory = string.IsNullOrEmpty(workingDir) ? RepoRoot : Path.GetDirectoryName(workingDir),
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    RedirectStandardInput = !string.IsNullOrEmpty(stdinContent),
                    CreateNoWindow = true,
                };
                using (var proc = Process.Start(psi))
                {
                    if (proc == null) return (false, "", "Process.Start returned null");
                    if (!string.IsNullOrEmpty(stdinContent))
                    {
                        proc.StandardInput.Write(stdinContent);
                        proc.StandardInput.Close();
                    }
                    var stdout = proc.StandardOutput.ReadToEnd();
                    var stderr = proc.StandardError.ReadToEnd();
                    proc.WaitForExit(timeout: TimeSpan.FromSeconds(30));
                    return (proc.ExitCode == 0, stdout, stderr);
                }
            }
            catch (Exception ex)
            {
                return (false, "", ex.Message);
            }
        }

        private static string JsonEscape(string value)
        {
            if (value == null) return "\"\"";
            // Escape backslashes and quotes for safe embedding in Python string literal
            var escaped = value.Replace("\\", "\\\\").Replace("\"", "\\\"");
            return "\"" + escaped + "\"";
        }
    }

    // ── DTOs ─────────────────────────────────────────────────────────────

    public class HarnessStartParams
    {
        public string Project { get; set; }
        public string Mode { get; set; }
        public string SourceCodePath { get; set; }
        public string AppUrl { get; set; }
        public string LoginUsername { get; set; }
        public string LoginPassword { get; set; }
        public string DbLibraryProjectId { get; set; }
        public string FromStage { get; set; }
        public bool SkipRuntimeProbe { get; set; }
        public bool SkipPrecheck { get; set; }
        public bool SkipSelfVerify { get; set; }
        /// <summary>
        /// Phase 1 Task 1.5: When true, passes `--llm-augmented` to subprocess
        /// AND forwards AZURE_OPENAI_* env vars. Per spec §4 Principle 4 —
        /// AI is opt-in (default false). When env vars are missing, the
        /// Python side falls back to rule-based (no regression).
        /// </summary>
        public bool LlmAugmented { get; set; }
        /// <summary>
        /// Theme 5: When true, passes `--auto-execute` to the subprocess.
        /// After import_postprocess, the pipeline enqueues all imported
        /// cases via TestCaseEnqueueService (transitions RunResult=NotRun →
        /// RunStatus=NoStart). Default false — the pipeline stops at
        /// import_postprocess and cases stay NotRun. The Harness Console
        /// shows a post-completion CTA banner when this is false.
        /// </summary>
        public bool AutoExecute { get; set; }
    }

    public class HarnessStatusResult
    {
        public string RunId { get; set; }
        public string Project { get; set; }
        public string Mode { get; set; }
        public string Status { get; set; } // running / success / failed / cancelled / not_found
        public DateTime? StartedAt { get; set; }
        public DateTime? FinishedAt { get; set; }
        public int? ExitCode { get; set; }
        public string Error { get; set; }
        public string CurrentStage { get; set; }
        public List<HarnessLogLine> Logs { get; set; }
        public int NextFromIndex { get; set; }
        public int TotalLogLines { get; set; }
    }

    public class HarnessLogLine
    {
        public DateTime Ts { get; set; }
        public string Stream { get; set; } // stdout / stderr / stage / error
        public string Text { get; set; }
    }

    // ── spec: restore-llm-fallback-with-throttling-and-incremental-harness Task 9 ──
    // Suite-level + case-level + stage-level harness run parameter DTOs.
    // These mirror the 4 API endpoints in HarnessController:
    //   RunSuite  → SuiteHarnessParams  → StartSuitePipeline
    //   RunCase   → CaseHarnessParams   → StartCasePipeline
    //   RunStage  → StageHarnessParams  → StartStagePipeline
    //   ReProbe   → ReProbeHarnessParams → StartReProbePipeline
    //   RunDriftRecovery → DriftRecoveryParams → StartDriftRecoveryPipeline
    // ──────────────────────────────────────────────────────────────────────

    /// <summary>
    /// spec Task 9 SubTask 9.4/9.5 — Parameters for suite-level harness run.
    /// Passed to HarnessBLL.StartSuitePipeline. Supports case filtering
    /// (caseStatus / llmEligible / staleBefore / tag) and 4 stage-selection
    /// strategies (harness_suite / reprobe_source / reprecheck / full_reharness).
    /// </summary>
    public class SuiteHarnessParams
    {
        /// <summary>Suite ID (required, must be positive).</summary>
        public long SuiteId { get; set; }

        /// <summary>
        /// Stage-selection strategy. One of:
        ///   "harness_suite" (default) — standardize + resolver + scenario_coverage_check
        ///   "reprobe_source" — source_probe + runtime_census + standardize + resolver
        ///   "reprecheck" — standardize + resolver + precheck
        ///   "full_reharness" — all 8 stages (DANGEROUS, regenerates cases)
        ///   "standardize_resolver_only" (Task 15.5) — standardize + resolver only
        /// Null/empty defaults to "harness_suite".
        /// </summary>
        public string Strategy { get; set; }

        /// <summary>
        /// Filter: only re-harness cases whose latest RunHistory status
        /// matches. One of "failed" / "passed" / "not_run". Null = no filter.
        /// </summary>
        public string CaseStatus { get; set; }

        /// <summary>
        /// Filter: only re-harness cases whose LlmFallbackEligible matches
        /// this value. Null = no filter.
        /// </summary>
        public bool? LlmEligible { get; set; }

        /// <summary>
        /// Filter: only re-harness cases whose IntentHintObtainedAt is
        /// BEFORE this timestamp (stale cases). Null = no filter.
        /// Cases with NULL IntentHintObtainedAt (never harnessed) are
        /// always considered stale.
        /// </summary>
        public DateTime? StaleBefore { get; set; }

        /// <summary>
        /// Filter (Task 15.6): when true, only re-harness cases whose
        /// BaseModifyTime > IntentHintObtainedAt (case was edited after last
        /// standardize). Cases with NULL IntentHintObtainedAt (never harnessed)
        /// are always considered stale. Default false = no filter.
        /// </summary>
        public bool StaleOnly { get; set; } = false;

        /// <summary>
        /// Filter: only re-harness cases whose Tag or Module contains this
        /// substring (case-insensitive). Null/empty = no filter.
        /// </summary>
        public string Tag { get; set; }

        /// <summary>
        /// Explicit case-id allow-list (suite page table row selection).
        /// P-Fix-BatchStandardize-Scope (2026-09-10): Batch Standardize used
        /// to standardize the WHOLE suite — for suites that contain every
        /// project case that meant 170 cases × 8 steps of LLM calls (the 429
        /// storm) and refreshed hints on cases nobody asked to touch.
        /// Strings (not longs) on purpose: the frontend sends row keys as
        /// JSON strings and System.Text.Json does not coerce string→long.
        /// Intersected with suite membership in FilterSuiteCasesAsync, so a
        /// stale selection can never widen the scope beyond the suite.
        /// </summary>
        public List<string> CaseIds { get; set; }
    }

    /// <summary>
    /// spec Task 9 SubTask 9.5 — Parameters for single-case harness run.
    /// Passed to HarnessBLL.StartCasePipeline.
    /// </summary>
    public class CaseHarnessParams
    {
        /// <summary>TestCase ID (required, must be positive).</summary>
        public long CaseId { get; set; }

        /// <summary>
        /// Comma-separated case-level sub-stages to run.
        /// Valid values: "standardize", "resolver", "standardize,resolver".
        /// Null/empty = default (standardize + resolver).
        /// </summary>
        public string Stages { get; set; }
    }

    /// <summary>
    /// spec Task 9 SubTask 9.5 — Parameters for batch single-stage run
    /// (all DB cases for a project). Passed to HarnessBLL.StartStagePipeline.
    /// </summary>
    public class StageHarnessParams
    {
        /// <summary>Project ID (required, must be positive).</summary>
        public long ProjectId { get; set; }

        /// <summary>
        /// Single stage to run for all cases. Valid values:
        /// "standardize" / "resolver".
        /// </summary>
        public string Stage { get; set; }
    }

    /// <summary>
    /// spec Task 9 SubTask 9.5 — Parameters for re-probe source run
    /// (source_probe + runtime_census only). Passed to
    /// HarnessBLL.StartReProbePipeline.
    /// </summary>
    public class ReProbeHarnessParams
    {
        /// <summary>Project ID (required, must be positive).</summary>
        public long ProjectId { get; set; }
    }

    /// <summary>
    /// spec: drift-one-click-recovery-suite Task 4 — Parameters for a
    /// one-click drift recovery run. Passed to
    /// HarnessBLL.StartDriftRecoveryPipeline.
    /// </summary>
    public class DriftRecoveryParams
    {
        /// <summary>Project ID (required, must be positive; resolved to slug for the CLI).</summary>
        public long ProjectId { get; set; }

        /// <summary>Environment ID (required, must not be empty).</summary>
        public string EnvironmentId { get; set; }
    }

    // ── Internal run state (not exposed via API) ───────────────────────

    internal class HarnessRunState
    {
        public string RunId { get; set; }
        public string Project { get; set; }
        public string Mode { get; set; }
        public string Status { get; set; }
        public DateTime StartedAt { get; set; }
        public DateTime? FinishedAt { get; set; }
        public int? ExitCode { get; set; }
        public string Error { get; set; }
        public string CurrentStage { get; set; }
        public HarnessStartParams Params { get; set; }
        public Process Process { get; set; }
        public List<HarnessLogLine> Logs { get; } = new List<HarnessLogLine>();
    }
}
