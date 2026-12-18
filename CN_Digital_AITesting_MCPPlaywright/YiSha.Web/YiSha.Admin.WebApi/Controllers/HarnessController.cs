using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// Harness pipeline API. Lets the HarnessConsole page start the Python
    /// semantic harness pipeline and stream live logs to the UI.
    ///
    /// Endpoints:
    ///   POST   /api/Harness/Start                       → start pipeline, returns runId
    ///   GET    /api/Harness/Status/{runId}              → poll status + incremental logs
    ///   POST   /api/Harness/Cancel/{runId}              → cancel a running pipeline
    ///   GET    /api/Harness/Recent                      → list recent runs
    ///
    /// AI Augmentation (per spec §0.6):
    ///   POST   /api/Harness/RevertArtifacts/{runId}    → revert L1-L6 LLM artifacts (spec §0.6.2)
    ///   GET    /api/Harness/CountArtifacts/{runId}     → count LLM artifacts (for "AI Enhanced" badge)
    ///   GET    /api/Harness/QuarantineList              → list L7 quarantine suggestions
    ///   POST   /api/Harness/QuarantineApprove          → approve suggestion (status->approved)
    ///   POST   /api/Harness/QuarantineReject           → reject suggestion
    ///   GET    /api/Harness/ArtifactHistory            → list archived per-run file versions (spec §0.6.6)
    ///   GET    /api/Harness/ArtifactArchive            → read a specific archived JSON file
    ///
    /// Suite-level + case-level harness (spec Task 9):
    ///   POST   /api/Harness/RunSuite                   → suite-level harness with 4 strategies + filtering
    ///   POST   /api/Harness/RunCase                    → single-case harness with stage selection
    ///   POST   /api/Harness/RunStage                   → batch single-stage (all DB cases for a project)
    ///   POST   /api/Harness/ReProbe                    → re-probe source code (source_probe + runtime_census)
    ///   POST   /api/Harness/RunDriftRecovery           → one-click drift recovery (detection → triage → rerun/regenerate → report)
    /// </summary>
    [Route("api/[controller]/[action]")]
    [ApiController]
    public class HarnessController : ControllerBase
    {
        private readonly HarnessBLL _bll;

        public HarnessController(HarnessBLL bll)
        {
            _bll = bll;
        }

        /// <summary>Start a new harness pipeline run.</summary>
        [HttpPost]
        public IActionResult Start([FromBody] HarnessStartParams p)
        {
            LogHelper.Info(
                $"[HarnessController.Start] enter — project={p?.Project ?? "(null)"}, "
                + $"mode={p?.Mode ?? "(default)"}, fromStage={p?.FromStage ?? "(none)"}, "
                + $"llmAugmented={p?.LlmAugmented ?? false}, "
                + $"skipRuntimeProbe={p?.SkipRuntimeProbe ?? false}, "
                + $"skipPrecheck={p?.SkipPrecheck ?? false}, "
                + $"skipSelfVerify={p?.SkipSelfVerify ?? false}, "
                + $"hasLoginUser={!string.IsNullOrEmpty(p?.LoginUsername)}, "
                + $"hasAppUrl={!string.IsNullOrEmpty(p?.AppUrl)}");
            var runId = _bll.StartPipeline(p);
            LogHelper.Info(
                $"[HarnessController.Start] exit — runId={runId}, project={p?.Project}");
            return Ok(new { runId, status = "running" });
        }

        /// <summary>
        /// Poll status + new log lines for a pipeline run.
        /// Pass ?fromIndex=N to only fetch logs added after index N
        /// (incremental polling — reduces payload size on long-running pipelines).
        /// </summary>
        [HttpGet("{runId}")]
        public IActionResult Status([FromRoute] string runId, [FromQuery] int fromIndex = 0)
        {
            var result = _bll.GetStatus(runId, fromIndex);
            // Status is polled every 2s — only log non-running terminal states
            // to avoid log spam (one line per poll cycle × N runs is too noisy).
            if (result.Status != "running")
            {
                LogHelper.Info(
                    $"[HarnessController.Status] terminal poll — runId={runId}, "
                    + $"status={result.Status}, exitCode={result.ExitCode?.ToString() ?? "(none)"}, "
                    + $"totalLogLines={result.TotalLogLines}, fromIndex={fromIndex}");
            }
            return Ok(result);
        }

        /// <summary>Cancel a running pipeline (kill subprocess).</summary>
        [HttpPost("{runId}")]
        public IActionResult Cancel([FromRoute] string runId)
        {
            LogHelper.Info($"[HarnessController.Cancel] enter — runId={runId}");
            var ok = _bll.Cancel(runId);
            LogHelper.Info(
                $"[HarnessController.Cancel] exit — runId={runId}, cancelled={ok}");
            return Ok(new { runId, cancelled = ok });
        }

        /// <summary>List recent runs (for history / dashboard).</summary>
        [HttpGet]
        public IActionResult Recent([FromQuery] int limit = 10)
        {
            var list = _bll.ListRecent(limit);
            LogHelper.Info(
                $"[HarnessController.Recent] — limit={limit}, returned={list.Count}");
            return Ok(list);
        }

        // ── AI Augmentation endpoints (spec §0.6) ──────────────────────────

        /// <summary>
        /// Revert AI artifacts (top-level `source: "llm"` entries) from the
        /// per-run output files of the specified run's project.
        ///
        /// Per spec §0.6.2 revert boundary:
        /// - Reverted: top-level array elements with `source: "llm"` in per-run files
        /// - NOT reverted: downstream per-run files (L3 cases built from L1 rules persist)
        /// - NOT reverted: data imported to external systems (DB rows unchanged)
        ///
        /// Confirmation dialog (frontend) must mention keywords: "Downstream",
        /// "NOT be reverted", "re-run without `--llm-augmented`", "DB imports".
        /// </summary>
        [HttpPost("{runId}")]
        public IActionResult RevertArtifacts([FromRoute] string runId)
        {
            LogHelper.Info(
                $"[HarnessController.RevertArtifacts] enter — runId={runId} "
                + "(spec §0.6.2 — deletes top-level `source: \"llm\"` entries only; "
                + "downstream per-run files + DB imports NOT reverted)");
            var deleted = _bll.RevertArtifacts(runId);
            var totalDeleted = deleted.Values.Sum();
            LogHelper.Info(
                $"[HarnessController.RevertArtifacts] exit — runId={runId}, "
                + $"perFile={string.Join(",", deleted.Select(kv => $"{kv.Key}={kv.Value}"))}, "
                + $"totalDeleted={totalDeleted}");
            return Ok(new { runId, reverted = deleted, totalDeleted });
        }

        /// <summary>
        /// Count LLM artifacts per per-run file. Used by the frontend to
        /// populate the "AI Enhanced" badge tooltip with per-plugin breakdown.
        /// </summary>
        [HttpGet("{runId}")]
        public IActionResult CountArtifacts([FromRoute] string runId)
        {
            var counts = _bll.CountLlmArtifacts(runId);
            var total = counts.Values.Sum();
            LogHelper.Info(
                $"[HarnessController.CountArtifacts] — runId={runId}, "
                + $"perFile={string.Join(",", counts.Select(kv => $"{kv.Key}={kv.Value}"))}, "
                + $"total={total}");
            return Ok(new { runId, counts, total });
        }

        /// <summary>
        /// List L7 quarantine suggestions for a project.
        /// Returns JSON string (caller parses it into the frontend list).
        /// Per spec §0.6.3: "Quarantine Review" panel is a separate page,
        /// NOT embedded in stage cards.
        /// </summary>
        [HttpGet]
        public IActionResult QuarantineList([FromQuery] string project)
        {
            LogHelper.Info(
                $"[HarnessController.QuarantineList] enter — project={project ?? "(null)"}");
            var json = _bll.ListQuarantineSuggestions(project ?? "");
            // Log the count only — JSON payload can be large.
            var count = json?.Count(c => c == '{') ?? 0; // rough count of top-level objects
            LogHelper.Info(
                $"[HarnessController.QuarantineList] exit — project={project}, "
                + $"returnedSuggestions~={count}, payloadBytes={json?.Length ?? 0}");
            return Content(json, "application/json");
        }

        /// <summary>
        /// Approve a quarantine suggestion. Sets status="approved",
        /// validated_count=0 (counter increments on next 3 successful pipeline
        /// runs). Auto-promote fires at next StartPipeline entry when
        /// validated_count >= 3 (per spec §0.6.3 promote trigger).
        /// </summary>
        [HttpPost]
        public IActionResult QuarantineApprove([FromQuery] string project, [FromQuery] string suggestionId,
            [FromQuery] string reviewer = "", [FromQuery] string comment = "")
        {
            LogHelper.Info(
                $"[HarnessController.QuarantineApprove] enter — project={project}, "
                + $"suggestionId={suggestionId}, reviewer={(string.IsNullOrEmpty(reviewer) ? "(anonymous)" : reviewer)}, "
                + $"comment={(string.IsNullOrEmpty(comment) ? "(none)" : "provided")}");
            var ok = _bll.ApproveSuggestion(project ?? "", suggestionId ?? "", reviewer, comment);
            LogHelper.Info(
                $"[HarnessController.QuarantineApprove] exit — project={project}, "
                + $"suggestionId={suggestionId}, approved={ok} "
                + $"(if true: validated_count=0/3, will auto-promote after 3 successful runs)");
            return Ok(new { project, suggestionId, approved = ok });
        }

        /// <summary>
        /// Reject a quarantine suggestion. Sets status="rejected" and resets
        /// validated_count to 0 (so it can't accidentally promote).
        /// </summary>
        [HttpPost]
        public IActionResult QuarantineReject([FromQuery] string project, [FromQuery] string suggestionId,
            [FromQuery] string reviewer = "", [FromQuery] string comment = "")
        {
            LogHelper.Info(
                $"[HarnessController.QuarantineReject] enter — project={project}, "
                + $"suggestionId={suggestionId}, reviewer={(string.IsNullOrEmpty(reviewer) ? "(anonymous)" : reviewer)}, "
                + $"comment={(string.IsNullOrEmpty(comment) ? "(none)" : "provided")}");
            var ok = _bll.RejectSuggestion(project ?? "", suggestionId ?? "", reviewer, comment);
            LogHelper.Info(
                $"[HarnessController.QuarantineReject] exit — project={project}, "
                + $"suggestionId={suggestionId}, rejected={ok} "
                + "(if true: validated_count reset to 0, cannot accidentally promote)");
            return Ok(new { project, suggestionId, rejected = ok });
        }

        /// <summary>
        /// List archived per-run file versions (spec §0.6.6 — 5 most recent
        /// per file). Returns JSON for the frontend "View History" dropdown.
        /// </summary>
        [HttpGet]
        public IActionResult ArtifactHistory([FromQuery] string project)
        {
            LogHelper.Info(
                $"[HarnessController.ArtifactHistory] enter — project={project ?? "(null)"} "
                + "(spec §0.6.6 — 5 most recent per file, FIFO retention)");
            var json = _bll.ListArtifactHistory(project ?? "");
            LogHelper.Info(
                $"[HarnessController.ArtifactHistory] exit — project={project}, "
                + $"payloadBytes={json?.Length ?? 0}");
            return Content(json, "application/json");
        }

        /// <summary>
        /// Read a specific archived JSON file. Used by the frontend "View Diff"
        /// modal to compare current vs an archived version (spec §0.6.6).
        /// </summary>
        [HttpGet]
        public IActionResult ArtifactArchive([FromQuery] string project, [FromQuery] string filename)
        {
            LogHelper.Info(
                $"[HarnessController.ArtifactArchive] enter — project={project}, "
                + $"filename={filename}");
            var content = _bll.ReadArchivedFile(project ?? "", filename ?? "");
            LogHelper.Info(
                $"[HarnessController.ArtifactArchive] exit — project={project}, "
                + $"filename={filename}, payloadBytes={content?.Length ?? 0}");
            return Content(content, "application/json");
        }

        // ─── spec: harness-business-content-persist-to-db EF-migration ──────
        // Python-side DB writes now go through these C# endpoints (EF Core).
        // Replaces direct SQL MERGE/UPDATE in Python quarantine_manager.py
        // and pipeline_run_report.py — all DB writes go through EF Core.
        // ──────────────────────────────────────────────────────────────────

        /// <summary>
        /// spec: harness-business-content-persist-to-db EF-migration
        ///
        /// Save a pipeline run report to DB (EF Core Upsert by RunGuid).
        /// Python pipeline_run_report._upsert_report_to_db calls this.
        /// </summary>
        [HttpPost]
        public async Task<IActionResult> SaveReport([FromBody] HarnessRunReportEntity input)
        {
            LogHelper.Info(
                $"[HarnessController.SaveReport] enter — runGuid={input?.RunGuid ?? "(null)"}, "
                + $"projectId={input?.ProjectId ?? 0}, status={input?.OverallStatus ?? "(none)"}");
            var reportService = new YiSha.Service.AIMCPPlaywright.HarnessRunReportService();
            var ok = await reportService.UpsertByRunGuidAsync(input);
            LogHelper.Info(
                $"[HarnessController.SaveReport] exit — runGuid={input?.RunGuid}, ok={ok}");
            return Ok(new { runGuid = input?.RunGuid, saved = ok });
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db EF-migration
        ///
        /// Save a quarantine suggestion to DB (EF Core Upsert by SuggestionId).
        /// Python quarantine_manager._upsert_suggestion_to_db calls this.
        /// </summary>
        [HttpPost]
        public async Task<IActionResult> SaveQuarantineSuggestion([FromBody] HarnessQuarantineSuggestionEntity input)
        {
            LogHelper.Info(
                $"[HarnessController.SaveQuarantineSuggestion] enter — suggestionId={input?.SuggestionId ?? "(null)"}, "
                + $"projectId={input?.ProjectId ?? 0}, canonicalFile={input?.CanonicalFile ?? "(none)"}");
            var suggService = new YiSha.Service.AIMCPPlaywright.HarnessQuarantineSuggestionService();
            var ok = await suggService.UpsertBySuggestionIdAsync(input);
            LogHelper.Info(
                $"[HarnessController.SaveQuarantineSuggestion] exit — suggestionId={input?.SuggestionId}, ok={ok}");
            return Ok(new { suggestionId = input?.SuggestionId, saved = ok });
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db EF-migration
        ///
        /// Update a quarantine suggestion's status in DB (EF Core Update).
        /// Python quarantine_manager._update_suggestion_status_in_db calls this.
        /// </summary>
        [HttpPost]
        public async Task<IActionResult> UpdateQuarantineStatus([FromBody] UpdateQuarantineStatusInput input)
        {
            LogHelper.Info(
                $"[HarnessController.UpdateQuarantineStatus] enter — suggestionId={input?.SuggestionId ?? "(null)"}, "
                + $"newStatus={input?.NewStatus ?? "(none)"}, reviewer={input?.Reviewer ?? "(none)"}");
            var suggService = new YiSha.Service.AIMCPPlaywright.HarnessQuarantineSuggestionService();
            var ok = await suggService.UpdateStatusAsync(
                input.SuggestionId ?? "", input.NewStatus ?? "",
                input.Reviewer ?? "", input.Comment ?? "",
                input.ResetValidatedCount);
            LogHelper.Info(
                $"[HarnessController.UpdateQuarantineStatus] exit — suggestionId={input?.SuggestionId}, ok={ok}");
            return Ok(new { suggestionId = input?.SuggestionId, updated = ok });
        }

        /// <summary>
        /// spec: harness-business-content-persist-to-db EF-migration
        ///
        /// Save a canonical file's content to DB (EF Core Upsert by
        /// ProjectId + FileName). Python quarantine_manager.
        /// _upsert_canonical_file_to_db calls this.
        /// </summary>
        [HttpPost]
        public async Task<IActionResult> SaveCanonicalFile([FromBody] SaveCanonicalFileInput input)
        {
            LogHelper.Info(
                $"[HarnessController.SaveCanonicalFile] enter — projectId={input?.ProjectId ?? 0}, "
                + $"fileName={input?.FileName ?? "(none)"}, contentBytes={input?.Content?.Length ?? 0}");
            var canonicalService = new YiSha.Service.AIMCPPlaywright.HarnessCanonicalFileService();
            var ok = await canonicalService.UpsertByProjectAndFileNameAsync(
                input.ProjectId, input.FileName ?? "", input.Content ?? "", input.Source ?? "rule");
            LogHelper.Info(
                $"[HarnessController.SaveCanonicalFile] exit — projectId={input?.ProjectId}, "
                + $"fileName={input?.FileName}, ok={ok}");
            return Ok(new { projectId = input?.ProjectId, fileName = input?.FileName, saved = ok });
        }

        // ── spec: harness-console-ux-fixes Task 1 — Step 2 inputs persistence ──

        /// <summary>
        /// Save Step 2 form inputs to DB (EF Core Upsert by ProjectId).
        /// Frontend calls this on debounced input change.
        /// </summary>
        [HttpPost]
        public async Task<IActionResult> SaveInputs([FromBody] HarnessInputsEntity input)
        {
            LogHelper.Info(
                $"[HarnessController.SaveInputs] enter — projectId={input?.ProjectId ?? 0}, "
                + $"mode={input?.Mode ?? "(none)"}, hasSourceCodePath={!string.IsNullOrEmpty(input?.SourceCodePath)}");
            var inputService = new YiSha.Service.AIMCPPlaywright.HarnessInputsService();
            var ok = await inputService.UpsertByProjectIdAsync(input);
            LogHelper.Info(
                $"[HarnessController.SaveInputs] exit — projectId={input?.ProjectId}, ok={ok}");
            return Ok(new { projectId = input?.ProjectId, saved = ok });
        }

        /// <summary>
        /// Load saved Step 2 form inputs from DB by projectId.
        /// Frontend calls this on page load / project selection change.
        /// NOTE: projectId is received as string (not long) because values
        /// like 1001196378115809280 exceed JS Number.MAX_SAFE_INTEGER (2^53-1).
        /// The frontend sends the raw string from projectList[].id to avoid
        /// precision loss in the URL query string.
        /// </summary>
        [HttpGet]
        public async Task<IActionResult> LoadInputs([FromQuery] string projectId)
        {
            // Parse to long for the DB query — the string was never converted
            // to a JS number on the frontend, so no precision was lost.
            long projectIdLong = 0;
            if (!long.TryParse(projectId, out projectIdLong))
            {
                LogHelper.Info(
                    $"[HarnessController.LoadInputs] bad projectId (not numeric) — projectId=\"{projectId}\"");
                return Ok(null);
            }
            LogHelper.Info(
                $"[HarnessController.LoadInputs] enter — projectId={projectIdLong} (from string \"{projectId}\")");
            var inputService = new YiSha.Service.AIMCPPlaywright.HarnessInputsService();
            var entity = await inputService.GetByProjectIdAsync(projectIdLong);
            LogHelper.Info(
                $"[HarnessController.LoadInputs] exit — projectId={projectIdLong}, found={entity != null}");
            return Ok(entity);
        }

        // ── spec: harness-console-ux-fixes Task 9 — clean intermediate artifacts ──

        /// <summary>
        /// Clean intermediate JSON artifacts for a project (clean restart).
        /// Does NOT delete canonical files or DB rows.
        /// Spec: harness-console-ux-fixes/spec.md Task 9.
        /// </summary>
        [HttpPost("{projectSlug}")]
        public IActionResult CleanProjectArtifacts([FromRoute] string projectSlug)
        {
            LogHelper.Info(
                $"[HarnessController.CleanProjectArtifacts] enter — project={projectSlug}");
            var result = _bll.CleanProjectArtifacts(projectSlug);
            // BLL returns an anonymous type (cleared/skipped lists). Accessing
            // its properties via `dynamic` here fails because the BLL lives in
            // a different assembly and anonymous-type members are internal —
            // the cross-assembly dynamic binder cannot see them. The BLL
            // already logs cleared/skipped counts, so we keep this log simple.
            LogHelper.Info(
                $"[HarnessController.CleanProjectArtifacts] exit — project={projectSlug} (counts logged by BLL)");
            return Ok(result);
        }

        // ── spec: restore-llm-fallback-with-throttling-and-incremental-harness Task 9 ──
        // Suite-level + case-level + stage-level + re-probe harness endpoints.
        // All return jobId immediately; pipeline runs in background.
        // Frontend polls GET /api/Harness/Status/{jobId} for progress.
        // ──────────────────────────────────────────────────────────────────────

        /// <summary>
        /// spec Task 9 SubTask 9.4/9.5 — Run harness on a suite's cases.
        ///
        /// Supports 4 stage-selection strategies (via SuiteHarnessParams.Strategy):
        ///   "harness_suite" (default) — standardize + resolver
        ///   "reprobe_source" — source_probe + runtime_census + standardize + resolver
        ///   "reprecheck" — standardize + resolver + precheck
        ///   "full_reharness" — all 8 stages (DANGEROUS, regenerates cases)
        ///
        /// Supports case filtering (via SuiteHarnessParams fields):
        ///   caseStatus: "failed" / "passed" / "not_run"
        ///   llmEligible: true / false
        ///   staleBefore: ISO time (re-harness cases harnessed before this)
        ///   tag: substring match on Tag or Module
        ///
        /// Returns jobId immediately; pipeline runs in background.
        /// Frontend polls GET /api/Harness/Status/{jobId} for progress.
        /// </summary>
        [HttpPost]
        public async Task<IActionResult> RunSuite([FromBody] SuiteHarnessParams p)
        {
            LogHelper.Info(
                $"[HarnessController.RunSuite] enter — suiteId={p?.SuiteId ?? 0}, "
                + $"strategy={p?.Strategy ?? "(default)"}, "
                + $"caseStatus={p?.CaseStatus ?? "(none)"}, "
                + $"llmEligible={p?.LlmEligible?.ToString() ?? "(none)"}, "
                + $"staleBefore={p?.StaleBefore?.ToString("o") ?? "(none)"}, "
                + $"tag={p?.Tag ?? "(none)"}");
            try
            {
                var jobId = await _bll.StartSuitePipeline(p);
                LogHelper.Info(
                    $"[HarnessController.RunSuite] exit — suiteId={p?.SuiteId}, jobId={jobId}");
                return Ok(new { jobId, status = "running" });
            }
            catch (ArgumentException ex)
            {
                LogHelper.Warn(
                    $"[HarnessController.RunSuite] bad request — suiteId={p?.SuiteId}, error={ex.Message}");
                return BadRequest(new { error = ex.Message });
            }
            catch (InvalidOperationException ex)
            {
                LogHelper.Warn(
                    $"[HarnessController.RunSuite] not found — suiteId={p?.SuiteId}, error={ex.Message}");
                return NotFound(new { error = ex.Message });
            }
        }

        /// <summary>
        /// spec Task 9 SubTask 9.5 — Run harness on a single case.
        ///
        /// Stages parameter (CaseHarnessParams.Stages) is a comma-separated
        /// list of case-level sub-stages: "standardize", "resolver",
        /// "standardize,resolver". Null/empty = default (standardize + resolver).
        ///
        /// Returns jobId immediately; pipeline runs in background.
        /// </summary>
        [HttpPost]
        public async Task<IActionResult> RunCase([FromBody] CaseHarnessParams p)
        {
            LogHelper.Info(
                $"[HarnessController.RunCase] enter — caseId={p?.CaseId ?? 0}, "
                + $"stages={p?.Stages ?? "(default)"}");
            try
            {
                var jobId = await _bll.StartCasePipeline(p);
                LogHelper.Info(
                    $"[HarnessController.RunCase] exit — caseId={p?.CaseId}, jobId={jobId}");
                return Ok(new { jobId, status = "running" });
            }
            catch (ArgumentException ex)
            {
                LogHelper.Warn(
                    $"[HarnessController.RunCase] bad request — caseId={p?.CaseId}, error={ex.Message}");
                return BadRequest(new { error = ex.Message });
            }
            catch (InvalidOperationException ex)
            {
                LogHelper.Warn(
                    $"[HarnessController.RunCase] not found — caseId={p?.CaseId}, error={ex.Message}");
                return NotFound(new { error = ex.Message });
            }
        }

        /// <summary>
        /// spec Task 9 SubTask 9.5 — Run a single stage on all DB cases for
        /// a project (batch single-stage).
        ///
        /// StageHarnessParams.Stage is a single stage: "standardize" or "resolver".
        ///
        /// Returns jobId immediately; pipeline runs in background.
        /// </summary>
        [HttpPost]
        public async Task<IActionResult> RunStage([FromBody] StageHarnessParams p)
        {
            LogHelper.Info(
                $"[HarnessController.RunStage] enter — projectId={p?.ProjectId ?? 0}, "
                + $"stage={p?.Stage ?? "(none)"}");
            try
            {
                var jobId = await _bll.StartStagePipeline(p);
                LogHelper.Info(
                    $"[HarnessController.RunStage] exit — projectId={p?.ProjectId}, jobId={jobId}");
                return Ok(new { jobId, status = "running" });
            }
            catch (ArgumentException ex)
            {
                LogHelper.Warn(
                    $"[HarnessController.RunStage] bad request — projectId={p?.ProjectId}, error={ex.Message}");
                return BadRequest(new { error = ex.Message });
            }
            catch (InvalidOperationException ex)
            {
                LogHelper.Warn(
                    $"[HarnessController.RunStage] not found — projectId={p?.ProjectId}, error={ex.Message}");
                return NotFound(new { error = ex.Message });
            }
        }

        /// <summary>
        /// spec Task 9 SubTask 9.5 — Re-probe project source code
        /// (source_probe + runtime_census only, skips stages 3-8).
        ///
        /// Use when the project's source code has changed and the semantic
        /// snapshot needs to be regenerated. Does NOT regenerate cases.
        ///
        /// Returns jobId immediately; pipeline runs in background.
        /// </summary>
        [HttpPost]
        public async Task<IActionResult> ReProbe([FromBody] ReProbeHarnessParams p)
        {
            LogHelper.Info(
                $"[HarnessController.ReProbe] enter — projectId={p?.ProjectId ?? 0}");
            try
            {
                var jobId = await _bll.StartReProbePipeline(p);
                LogHelper.Info(
                    $"[HarnessController.ReProbe] exit — projectId={p?.ProjectId}, jobId={jobId}");
                return Ok(new { jobId, status = "running" });
            }
            catch (ArgumentException ex)
            {
                LogHelper.Warn(
                    $"[HarnessController.ReProbe] bad request — projectId={p?.ProjectId}, error={ex.Message}");
                return BadRequest(new { error = ex.Message });
            }
            catch (InvalidOperationException ex)
            {
                LogHelper.Warn(
                    $"[HarnessController.ReProbe] not found — projectId={p?.ProjectId}, error={ex.Message}");
                return NotFound(new { error = ex.Message });
            }
        }

        /// <summary>
        /// spec: drift-one-click-recovery-suite Task 4 — One-click drift
        /// recovery pipeline (detection → triage → rerun/regenerate → report).
        ///
        /// Both projectId (resolved to slug server-side) and environmentId are
        /// required. Invalid values are rejected by the BLL with
        /// ArgumentException → BadRequest, the same error-response style as
        /// RunSuite/RunCase/RunStage/ReProbe.
        ///
        /// Returns jobId immediately; pipeline runs in background.
        /// Frontend polls GET /api/Harness/Status/{jobId} for progress.
        /// </summary>
        [HttpPost]
        public async Task<IActionResult> RunDriftRecovery([FromBody] DriftRecoveryParams p)
        {
            LogHelper.Info(
                $"[HarnessController.RunDriftRecovery] enter — projectId={p?.ProjectId ?? 0}, "
                + $"environmentId={p?.EnvironmentId ?? "(none)"}");
            try
            {
                var jobId = await _bll.StartDriftRecoveryPipeline(p?.ProjectId ?? 0, p?.EnvironmentId);
                LogHelper.Info(
                    $"[HarnessController.RunDriftRecovery] exit — projectId={p?.ProjectId}, jobId={jobId}");
                return Ok(new { jobId, status = "running" });
            }
            catch (ArgumentException ex)
            {
                LogHelper.Warn(
                    $"[HarnessController.RunDriftRecovery] bad request — projectId={p?.ProjectId}, error={ex.Message}");
                return BadRequest(new { error = ex.Message });
            }
            catch (InvalidOperationException ex)
            {
                LogHelper.Warn(
                    $"[HarnessController.RunDriftRecovery] not found — projectId={p?.ProjectId}, error={ex.Message}");
                return NotFound(new { error = ex.Message });
            }
        }
    }

    /// <summary>
    /// Input for POST /api/Harness/UpdateQuarantineStatus.
    /// </summary>
    public class UpdateQuarantineStatusInput
    {
        public string SuggestionId { get; set; }
        public string NewStatus { get; set; }
        public string Reviewer { get; set; }
        public string Comment { get; set; }
        public bool ResetValidatedCount { get; set; }
    }

    /// <summary>
    /// Input for POST /api/Harness/SaveCanonicalFile.
    /// </summary>
    public class SaveCanonicalFileInput
    {
        public long ProjectId { get; set; }
        public string FileName { get; set; }
        public string Content { get; set; }
        public string Source { get; set; }
    }
}
