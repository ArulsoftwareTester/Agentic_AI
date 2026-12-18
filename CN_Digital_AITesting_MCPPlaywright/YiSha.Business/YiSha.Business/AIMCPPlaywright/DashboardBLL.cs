using System;
using System.Linq;
using System.Collections.Generic;
using System.IO;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace YiSha.Business.AIMCPPlaywright
{
    public class DashboardBLL
    {
        private SuiteService _suiteService = new SuiteService();
        private LibraryService _libraryService = new LibraryService();
        private TestCaseService _testCaseService = new TestCaseService();
        private TestCaseRunHistoryEntityService _runHistoryService = new TestCaseRunHistoryEntityService();
        private ProjectService _projectService = new ProjectService();
        // spec: harness-business-content-persist-to-db Task 5
        // HarnessRunReportService — DB-backed report reader. Replaces the
        // local pipeline_run_report.json file as the primary source so the
        // frontend PipelineOutcomeCard works cross-machine.
        private HarnessRunReportService _runReportService = new HarnessRunReportService();

        public async Task<TData<DashboardStatistics>> GetDashboardStatisticsAsync(long? projectId)
        {
            TData<DashboardStatistics> obj = new TData<DashboardStatistics>();
            try
            {
                var stats = new DashboardStatistics();

                var suiteListParam = new SuiteListParam();
                if (projectId.HasValue && projectId.Value > 0)
                {
                    suiteListParam.ProjectId = projectId.Value.ToString();
                }
                var suiteList = await _suiteService.GetList(suiteListParam);
                stats.TotalSuites = suiteList?.Count ?? 0;
                stats.ActiveSuites = suiteList?.Count(s => s.BaseIsDelete == 0) ?? 0;

                var libraryListParam = new LibraryListParam();
                if (projectId.HasValue && projectId.Value > 0)
                {
                    libraryListParam.ProjectId = projectId.Value.ToString();
                }
                var libraryList = await _libraryService.GetList(libraryListParam);
                stats.TotalLibraries = libraryList?.Count ?? 0;

                var testCaseListParam = new TestCaseListParam();
                if (projectId.HasValue && projectId.Value > 0)
                {
                    testCaseListParam.ProjectId = projectId.Value.ToString();
                }
                var testCaseList = await _testCaseService.GetList(testCaseListParam);
                stats.TotalTestCases = testCaseList?.Count ?? 0;

                var runHistoryParam = new TestCaseRunHistoryParam();
                if (projectId.HasValue && projectId.Value > 0)
                {
                    runHistoryParam.ProjectId = projectId.Value.ToString();
                }
                var runHistoryList = await _runHistoryService.GetList(runHistoryParam);
                stats.TotalRuns = runHistoryList?.Count ?? 0;
                var completedRuns = runHistoryList?.Where(r => r.RunStatus == TestCaseRunStatus.Finished).ToList();
                var passedRuns = completedRuns?.Where(r => r.RunResult == TestCaseRunResult.Success).ToList();
                stats.PassRate = completedRuns != null && completedRuns.Count > 0
                    ? Math.Round((double)passedRuns.Count / completedRuns.Count * 100, 1)
                    : 0;

                stats.CasesProcessed = stats.TotalTestCases;

                obj.Data = stats;
                obj.Tag = 1;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "Failed to load dashboard statistics";
                LogHelper.Error("GetDashboardStatisticsAsync error", ex);
            }
            return obj;
        }

        /// <summary>
        /// Get the latest pipeline run report for a project.
        ///
        /// spec: harness-business-content-persist-to-db Task 5
        ///
        /// Read order:
        ///   1. DB HarnessRunReportEntity (latest by ReportTime DESC) — primary
        ///      source. The Python pipeline writes this row at the end of
        ///      pipeline_run_report.finalize() via a MERGE upsert. DB is the
        ///      source of truth so the frontend PipelineOutcomeCard works
        ///      cross-machine (machine B without local notes/ dir can still
        ///      render the card by reading from DB).
        ///   2. Local notes/{slug}/harness/pipeline_run_report.json — fallback
        ///      when DB miss. Used when:
        ///        * Pipeline ran before this feature shipped (DB has no row).
        ///        * DB write failed but local file write succeeded.
        ///        * DB is unreachable (transient network issue).
        ///
        /// The returned payload has the same shape as
        /// pipeline_run_report.json so the frontend doesn't need to know
        /// whether the data came from DB or file.
        /// </summary>
        public async Task<TData<dynamic>> GetPipelineRunReportAsync(long? projectId)
        {
            TData<dynamic> obj = new TData<dynamic>();
            try
            {
                if (!projectId.HasValue || projectId.Value <= 0)
                {
                    obj.Tag = 0;
                    obj.Message = "ProjectId is required";
                    return obj;
                }

                var project = await _projectService.GetEntity(projectId.Value);
                if (project == null || string.IsNullOrEmpty(project.Name))
                {
                    obj.Tag = 0;
                    obj.Message = "Project not found";
                    return obj;
                }

                // ── Primary source: DB ──
                try
                {
                    var dbReport = await _runReportService.GetLatestByProjectAsync(projectId.Value);
                    if (dbReport != null && !string.IsNullOrEmpty(dbReport.StagesJson))
                    {
                        // StagesJson is the full pipeline_run_report.json payload
                        // (Python writes json.dumps(payload) into the column).
                        // Parse it back to a JObject so the frontend sees the
                        // same shape as the local-file path.
                        var payload = JObject.Parse(dbReport.StagesJson);
                        // P-Fix-StageMapZeroCounts: fill zero-count skipped/reused
                        // stages with last real-run counts from report history.
                        await PreserveHistoricalStageCountsAsync(payload, projectId.Value);
                        obj.Data = payload;
                        obj.Tag = 1;
                        LogHelper.Info(
                            $"[DashboardBLL.GetPipelineRunReportAsync] DB hit — projectId={projectId}, "
                            + $"runGuid={dbReport.RunGuid}, reportTime={dbReport.ReportTime}, "
                            + $"overallStatus={dbReport.OverallStatus}, "
                            + $"generated={dbReport.GeneratedCount}, imported={dbReport.ImportedCount}");
                        return obj;
                    }
                    LogHelper.Info(
                        $"[DashboardBLL.GetPipelineRunReportAsync] DB miss — projectId={projectId}, "
                        + "falling back to local pipeline_run_report.json "
                        + "(pipeline may have run before DB-write feature shipped, "
                        + "or DB write failed but local file write succeeded)");
                }
                catch (Exception dbEx)
                {
                    // DB read failure is non-fatal — fall through to local
                    // file path so the frontend still works during a DB outage.
                    LogHelper.Warn(
                        $"[DashboardBLL.GetPipelineRunReportAsync] DB read FAILED — "
                        + $"projectId={projectId}, error={dbEx.Message}. "
                        + "Falling back to local pipeline_run_report.json.");
                }

                // ── Fallback: local pipeline_run_report.json ──
                // Normalize project name to folder slug (lowercase + spaces->underscores),
                // matching the notes/{project_name}/harness directory layout.
                // P-Fix-CopyDrift: slug via canonical ProjectService.NormalizeProjectName.
                string projectSlug = ProjectService.NormalizeProjectName(project.Name);
                string reportPath = Path.Combine(
                    CmpRepoPaths.CmpRoot,
                    "notes",
                    projectSlug,
                    "harness",
                    "pipeline_run_report.json");

                if (!File.Exists(reportPath))
                {
                    obj.Tag = 0;
                    obj.Message = "Pipeline run report not found";
                    return obj;
                }

                string jsonContent = await File.ReadAllTextAsync(reportPath);
                var localPayload = JObject.Parse(jsonContent);
                // P-Fix-StageMapZeroCounts: same zero-count fallback as the
                // DB path (skipped/reused stages get last real-run counts).
                await PreserveHistoricalStageCountsAsync(localPayload, projectId.Value);
                obj.Data = localPayload;
                obj.Tag = 1;
                LogHelper.Info(
                    $"[DashboardBLL.GetPipelineRunReportAsync] Local file fallback — "
                    + $"projectId={projectId}, slug={projectSlug}, path={reportPath}");
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = "Failed to load pipeline run report";
                LogHelper.Error("GetPipelineRunReportAsync error", ex);
            }
            return obj;
        }

        /// <summary>
        /// P-Fix-StageMapZeroCounts: fill zero-count skipped/reused stages
        /// with counts from the last real run in report history.
        ///
        /// The Python pipeline records input_count=0 / output_count=0 for
        /// stages that did not execute in the current run (--from-stage
        /// incremental runs, --case-id / cases-driven runs). Its own
        /// _preserve_previous_counts only sees the local
        /// pipeline_run_report.json of the machine that ran the pipeline —
        /// when that file already holds an incremental run (or the console
        /// reads cross-machine from DB), the Harness Console Pipeline Stage
        /// Map showed misleading zeros.
        ///
        /// This display-layer fallback walks recent DB reports
        /// (ListRecentAsync, newest first) and, for every stage with
        /// status skipped/reused AND output_count == 0, merges the
        /// input_count/output_count/dropped of the most recent report in
        /// which that stage actually ran (status success/partial, or
        /// output_count &gt; 0 — the latter covers counts preserved by an
        /// earlier incremental run). The stage is marked
        /// "preserved": true (additive field; the frontend ignores
        /// unknown fields, so the DTO shape is unchanged).
        ///
        /// Failure-safe: any exception keeps the original stage values.
        /// </summary>
        private async Task PreserveHistoricalStageCountsAsync(JObject payload, long projectId)
        {
            try
            {
                var stages = payload?["stages"] as JArray;
                if (stages == null || stages.Count == 0) return;

                // Stages needing fallback: skipped/reused with zero output.
                var targets = stages
                    .OfType<JObject>()
                    .Where(s =>
                    {
                        var status = (string)s["status"];
                        var output = s["output_count"]?.Value<int>() ?? 0;
                        return (status == "skipped" || status == "reused") && output == 0;
                    })
                    .ToList();
                if (targets.Count == 0) return;

                var history = await _runReportService.ListRecentAsync(projectId, 20);
                if (history == null || history.Count == 0) return;

                // Per historical report: stage_name -> stage JObject.
                // Newest first (ListRecentAsync orders by ReportTime DESC).
                var historyIndexes = new List<Dictionary<string, JObject>>();
                foreach (var row in history)
                {
                    if (string.IsNullOrEmpty(row.StagesJson)) continue;
                    try
                    {
                        var prevStages = JObject.Parse(row.StagesJson)["stages"] as JArray;
                        if (prevStages == null) continue;
                        var index = new Dictionary<string, JObject>(StringComparer.OrdinalIgnoreCase);
                        foreach (var st in prevStages.OfType<JObject>())
                        {
                            var name = (string)st["stage_name"];
                            if (!string.IsNullOrEmpty(name) && !index.ContainsKey(name))
                                index[name] = st;
                        }
                        historyIndexes.Add(index);
                    }
                    catch (Exception parseEx)
                    {
                        // Malformed historical row — skip it, keep walking.
                        LogHelper.Warn(
                            $"[DashboardBLL.PreserveHistoricalStageCountsAsync] skip malformed "
                            + $"history row runGuid={row.RunGuid}: {parseEx.Message}");
                    }
                }

                foreach (var stage in targets)
                {
                    var name = (string)stage["stage_name"];
                    if (string.IsNullOrEmpty(name)) continue;
                    foreach (var index in historyIndexes)
                    {
                        if (!index.TryGetValue(name, out var prevStage)) continue;
                        var prevStatus = (string)prevStage["status"];
                        var prevOutput = prevStage["output_count"]?.Value<int>() ?? 0;
                        // The stage actually ran in that report (success/
                        // partial), or its counts were preserved by an
                        // earlier incremental run (output_count > 0).
                        var ranForReal =
                            prevStatus == "success"
                            || prevStatus == "partial"
                            || prevOutput > 0;
                        if (!ranForReal) continue;
                        stage["input_count"] = prevStage["input_count"]?.Value<int>() ?? 0;
                        stage["output_count"] = prevOutput;
                        stage["dropped"] = prevStage["dropped"]?.DeepClone() ?? new JArray();
                        stage["preserved"] = true;
                        LogHelper.Info(
                            $"[DashboardBLL.PreserveHistoricalStageCountsAsync] preserved counts "
                            + $"for stage '{name}' (status={(string)stage["status"]}, "
                            + $"In={stage["input_count"]}, Out={stage["output_count"]}) "
                            + "from report history");
                        break;
                    }
                }
            }
            catch (Exception ex)
            {
                // Non-blocking: keep original values on any history-lookup failure.
                LogHelper.Warn(
                    $"[DashboardBLL.PreserveHistoricalStageCountsAsync] fallback FAILED — "
                    + $"projectId={projectId}, error={ex.Message}. Keeping original counts.");
            }
        }
    }

    public class DashboardStatistics
    {
        public int TotalSuites { get; set; }
        public int ActiveSuites { get; set; }
        public int TotalLibraries { get; set; }
        public int TotalTestCases { get; set; }
        public int TotalRuns { get; set; }
        public double PassRate { get; set; }
        public int CasesProcessed { get; set; }
    }
}
