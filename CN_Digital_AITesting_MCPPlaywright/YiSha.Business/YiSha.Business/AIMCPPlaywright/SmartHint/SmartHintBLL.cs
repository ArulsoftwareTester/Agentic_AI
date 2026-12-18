using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// SmartHint business logic. Surfaces an inline "Ghost Intent Hint" when a
    /// specific step has failed in 3+ recent finished runs of the same
    /// (TestCaseId, EnvironmentId) pair, so the user can confirm what action the
    /// executor attempted. Also the future home of the daily tips API (Phase 2).
    /// Spec: ghost-intent-hint-and-smart-tips/spec.md §"Ghost Intent Hint".
    ///
    /// Data sources (no schema changes):
    ///   - TestCaseRunHistoryEntity: last N finished runs (RunGuid + TestStepComplete).
    ///   - DebugInfoEntity: per-step failure history (StepNo + RunGuid + Severity),
    ///     retained across runs (TestCaseRunResultEntity is purged to the latest run
    ///     on each new run start, so it cannot be used for historical counting).
    ///   - IntentHint is read from the latest run's TestStepComplete step definition
    ///     (legacy run history), with a fallback to TestCaseEntity.IntentHints for
    ///     new run history records produced after the unify-harness-update-flow spec
    ///     (Task 4 removed intent_hint from the TSC step skeleton; new TSC only
    ///     carries step_no/action/expectation, so IntentHint is loaded from the DB
    ///     IntentHints column via IntentHintBLL.GetIntentHintsAsync).
    /// </summary>
    public class SmartHintBLL
    {
        /// <summary>How many recent finished runs to inspect.</summary>
        private const int RecentRunsLimit = 10;

        /// <summary>Step-level failure threshold for surfacing the ghost card.</summary>
        private const int StepFailureThreshold = 3;

        private const string HumanMessage =
            "Take it easy — is this what you intended? If not, refine the case wording or ask the dev team to upgrade the capability.";

        private readonly TestCaseRunHistoryEntityService _runHistoryService;
        private readonly DebugInfoService _debugInfoService;
        private readonly IntentHintBLL _intentHintBll;

        public SmartHintBLL() : this(new TestCaseRunHistoryEntityService(), new DebugInfoService(), null) { }

        /// <summary>Testing seam: allows injecting mock services.</summary>
        internal SmartHintBLL(
            TestCaseRunHistoryEntityService runHistoryService,
            DebugInfoService debugInfoService,
            IntentHintBLL intentHintBll = null)
        {
            _runHistoryService = runHistoryService ?? new TestCaseRunHistoryEntityService();
            _debugInfoService = debugInfoService ?? new DebugInfoService();
            _intentHintBll = intentHintBll ?? new IntentHintBLL();
        }

        /// <summary>
        /// Returns the ghost hint payload for (testCaseId, environmentId), or
        /// { showGhost: false } when no step has failed in 3+ recent finished runs,
        /// or when the latest run's failed step carries no IntentHint. Never throws.
        /// </summary>
        public async Task<TData<GhostHintResult>> GetGhostHintAsync(long testCaseId, long environmentId)
        {
            var obj = new TData<GhostHintResult> { Tag = 1 };
            var empty = new GhostHintResult { ShowGhost = false };
            obj.Data = empty;
            try
            {
                var recentRuns = await GetRecentFinishedRunsAsync(testCaseId, environmentId);
                if (recentRuns.Count == 0) return obj;

                // Build stepNo -> set of runGuids from ALL historical error-level
                // DebugInfo entries (including soft-deleted). RunHistory only retains
                // the latest run per (TestCaseId, EnvironmentId), so iterating
                // recentRuns would miss older runs whose RunGuids are lost.
                // Querying DebugInfo directly by TestCaseId preserves the full history.
                var failureMap = await BuildStepFailureMapFromDebugInfoAsync(testCaseId);
                var qualifyingSteps = failureMap
                    .Where(kv => kv.Value.Count >= StepFailureThreshold)
                    .Select(kv => kv.Key)
                    .ToHashSet();
                if (qualifyingSteps.Count == 0) return obj;

                var latestRun = recentRuns[0];

                /* Spec: unify-harness-update-flow-and-promote-intenthint Decision 4 —
                 * IntentHints (TestCaseEntity.IntentHints DB column, populated by harness
                 * standardize) is the single source of truth. No TSC parsing fallback.
                 * Empty IntentHints → empty map → ShowGhost=false (matches "not yet
                 * harnessed" state). Legacy TSC intent_hint is not consumed. */
                var intentHintMap = latestRun.TestCaseId > 0
                    ? await BuildIntentHintMapFromDbAsync(latestRun.TestCaseId)
                    : new Dictionary<int, string>();

                var latestFailedSteps = await GetFailedStepNosAsync(latestRun.RunGuid);
                var ghost = BuildGhostHintFromMaps(failureMap, intentHintMap, latestFailedSteps);
                if (ghost.ShowGhost) obj.Data = ghost;
                return obj;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[SmartHint] GetGhostHintAsync failed (testCaseId={testCaseId}, env={environmentId}): {ex.Message}");
                obj.Data = empty;
                return obj;
            }
        }

        /// <summary>
        /// Last N finished runs for (testCaseId, environmentId), newest first.
        /// Filters RunStatus=Finished; orders by EndRunTime (falls back to BaseCreateTime).
        /// </summary>
        private async Task<List<TestCaseRunHistoryEntity>> GetRecentFinishedRunsAsync(long testCaseId, long environmentId)
        {
            var param = new TestCaseRunHistoryParam
            {
                TestCaseId = testCaseId,
                EnvironmentId = environmentId,
                RunStatus = new List<TestCaseRunStatus> { TestCaseRunStatus.Finished }
            };
            var list = await _runHistoryService.GetList(param);
            if (list == null) return new List<TestCaseRunHistoryEntity>();
            return list
                .OrderByDescending(r => r.EndRunTime ?? r.BaseCreateTime)
                .Take(RecentRunsLimit)
                .ToList();
        }

        /// <summary>
        /// Builds stepNo -> set of distinct runGuids from ALL historical error-level
        /// DebugInfo entries (including soft-deleted) for a TestCaseId. This bypasses
        /// RunHistory (which only retains the latest run) and aggregates failures
        /// across every run ever recorded for the case.
        /// </summary>
        private async Task<Dictionary<int, HashSet<string>>> BuildStepFailureMapFromDebugInfoAsync(long testCaseId)
        {
            var map = new Dictionary<int, HashSet<string>>();
            var errorEntries = await _debugInfoService.GetErrorEntriesByTestCaseIdIncludeDeleted(testCaseId);
            if (errorEntries == null) return map;

            foreach (var entry in errorEntries)
            {
                if (!entry.StepNo.HasValue || entry.StepNo.Value <= 0) continue;
                if (string.IsNullOrEmpty(entry.RunGuid)) continue;

                var stepNo = entry.StepNo.Value;
                if (!map.TryGetValue(stepNo, out var set))
                {
                    set = new HashSet<string>();
                    map[stepNo] = set;
                }
                set.Add(entry.RunGuid);
            }
            return map;
        }

        /// <summary>
        /// Distinct failed step numbers (Severity >= Error, StepNo &gt; 0) for a
        /// single run, ordered ascending. Includes soft-deleted entries so the
        /// historical failure count survives ClearTestCaseDebugInfo cleanup.
        /// </summary>
        private async Task<List<int>> GetFailedStepNosAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return new List<int>();
            var entries = await _debugInfoService.GetRunDebugInfoByGuidIncludeDeleted(runGuid);
            if (entries == null) return new List<int>();
            return entries
                .Where(e => e.StepNo.HasValue && e.StepNo.Value > 0
                            && e.Severity >= (int)DebugInfoSeverity.Error)
                .Select(e => e.StepNo.Value)
                .Distinct()
                .OrderBy(n => n)
                .ToList();
        }

        /// <summary>
        /// Spec: unify-harness-update-flow-and-promote-intenthint Decision 4 — reads
        /// IntentHint Target JSON per step from TestCaseEntity.IntentHints (DB column
        /// populated by harness standardize) and builds a step_no -> pretty-printed
        /// JSON map for ghost hint computation. This is the single source of intent
        /// hint data (no TSC parsing fallback).
        ///
        /// Returns an empty map when the case is not found, IntentHints is NULL
        /// (case not yet harnessed), or the call fails — the ghost hint simply
        /// does not surface, matching the existing "no IntentHint → ShowGhost=false"
        /// contract. Never throws.
        /// </summary>
        private async Task<Dictionary<int, string>> BuildIntentHintMapFromDbAsync(long caseId)
        {
            var map = new Dictionary<int, string>();
            try
            {
                var result = await _intentHintBll.GetIntentHintsAsync(caseId);
                if (result?.Tag != 1 || result.Data == null)
                {
                    LogHelper.Debug(
                        $"[SmartHint] BuildIntentHintMapFromDbAsync(case_id={caseId}) — " +
                        $"IntentHintBLL returned Tag={result?.Tag ?? -1}, no data");
                    return map;
                }

                foreach (var entry in result.Data)
                {
                    if (entry == null || entry.StepNo <= 0) continue;
                    if (entry.Target == null) continue;

                    try
                    {
                        var pretty = entry.Target.ToString(Formatting.Indented);
                        if (!string.IsNullOrEmpty(pretty))
                            map[entry.StepNo] = pretty;
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Debug(
                            $"[SmartHint] BuildIntentHintMapFromDbAsync(case_id={caseId}, " +
                            $"step_no={entry.StepNo}) — failed to serialize Target: {ex.Message}");
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[SmartHint] BuildIntentHintMapFromDbAsync(case_id={caseId}) failed: {ex.Message}");
            }
            return map;
        }

        /// <summary>
        /// Builds a one-line summary like "Attempting: click button 登录 in page context"
        /// from the IntentHint fields. Empty fields are skipped.
        /// </summary>
        internal static string BuildActionSummary(string intentHintJson)
        {
            if (string.IsNullOrWhiteSpace(intentHintJson)) return "";
            try
            {
                var jo = JObject.Parse(intentHintJson);
                var action = jo["action"]?.Value<string>();
                var targetType = jo["target_type"]?.Value<string>();
                var label = jo["label"]?.Value<string>();
                var context = jo["context"]?.Value<string>();

                var parts = new List<string>();
                if (!string.IsNullOrWhiteSpace(action)) parts.Add(action);
                if (!string.IsNullOrWhiteSpace(targetType)) parts.Add(targetType);
                if (!string.IsNullOrWhiteSpace(label)) parts.Add(label);

                var summary = "Attempting: " + string.Join(" ", parts);
                if (!string.IsNullOrWhiteSpace(context))
                    summary += $" in {context} context";
                return summary;
            }
            catch
            {
                return "Attempting: (unparseable intent)";
            }
        }

        /// <summary>
        /// Pure threshold-decision logic. Given a stepNo -> set-of-failed-runGuids map,
        /// a stepNo -> intentHint JSON map, and the latest run's failed step numbers
        /// (ascending), returns the first matching ghost hint payload, or
        /// { ShowGhost = false } when no step both (a) failed in 3+ runs AND
        /// (b) carries a non-empty IntentHint in the latest run.
        ///
        /// Extracted as an internal pure function so the threshold logic is testable
        /// without DB/mocks. Called by <see cref="GetGhostHintAsync"/>.
        /// </summary>
        internal static GhostHintResult BuildGhostHintFromMaps(
            Dictionary<int, HashSet<string>> failureMap,
            Dictionary<int, string> intentHintMap,
            List<int> latestFailedSteps)
        {
            var empty = new GhostHintResult { ShowGhost = false };
            if (failureMap == null || intentHintMap == null || latestFailedSteps == null)
                return empty;

            var qualifyingSteps = failureMap
                .Where(kv => kv.Value != null && kv.Value.Count >= StepFailureThreshold)
                .Select(kv => kv.Key)
                .ToHashSet();
            if (qualifyingSteps.Count == 0) return empty;

            foreach (var stepNo in latestFailedSteps)
            {
                if (!qualifyingSteps.Contains(stepNo)) continue;
                if (!intentHintMap.TryGetValue(stepNo, out var intentHint) || string.IsNullOrEmpty(intentHint))
                    continue;

                return new GhostHintResult
                {
                    ShowGhost = true,
                    FailedStepNo = stepNo,
                    IntentHint = intentHint,
                    ActionSummary = BuildActionSummary(intentHint),
                    HumanMessage = HumanMessage,
                    ConsecutiveStepFailures = failureMap[stepNo].Count
                };
            }
            return empty;
        }

        /// <summary>
        /// Returns the static smart tips from the embedded StaticSmartTips.json
        /// resource. Never throws; returns an empty list on any failure.
        /// </summary>
        public async Task<TData<DailyTipsResult>> GetDailyTipsAsync()
        {
            var obj = new TData<DailyTipsResult> { Tag = 1 };
            obj.Data = await LoadStaticTipsAsync();
            return obj;
        }

        /// <summary>
        /// Loads the StaticSmartTips.json embedded resource as the fallback tip set.
        /// Never throws; returns an empty list on any failure.
        /// </summary>
        private static async Task<DailyTipsResult> LoadStaticTipsAsync()
        {
            try
            {
                var json = await ReadEmbeddedResourceAsync("StaticSmartTips.json");
                if (string.IsNullOrEmpty(json))
                {
                    LogHelper.Warn("[SmartHint] StaticSmartTips.json not found, returning empty tips");
                    return new DailyTipsResult { Source = "static", Tips = new List<SmartTipItem>(), GeneratedAt = null };
                }
                var tips = JsonConvert.DeserializeObject<List<SmartTipItem>>(json) ?? new List<SmartTipItem>();
                return new DailyTipsResult { Source = "static", Tips = tips, GeneratedAt = null };
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[SmartHint] LoadStaticTipsAsync failed: {ex.Message}");
                return new DailyTipsResult { Source = "static", Tips = new List<SmartTipItem>(), GeneratedAt = null };
            }
        }

        /// <summary>
        /// Reads an embedded resource whose name ends with the given suffix.
        /// Searches the entry assembly first, then all loaded assemblies, so it
        /// works regardless of which project owns the resource.
        /// </summary>
        private static async Task<string> ReadEmbeddedResourceAsync(string nameSuffix)
        {
            var assembly = FindResourceAssembly(nameSuffix);
            if (assembly == null) return null;
            var resourceName = assembly.GetManifestResourceNames()
                .FirstOrDefault(n => n.EndsWith(nameSuffix, StringComparison.OrdinalIgnoreCase));
            if (string.IsNullOrEmpty(resourceName)) return null;
            using var stream = assembly.GetManifestResourceStream(resourceName);
            if (stream == null) return null;
            using var reader = new System.IO.StreamReader(stream);
            return await reader.ReadToEndAsync();
        }

        private static System.Reflection.Assembly FindResourceAssembly(string nameSuffix)
        {
            var entry = System.Reflection.Assembly.GetEntryAssembly();
            if (entry != null && HasResource(entry, nameSuffix)) return entry;
            foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
            {
                if (HasResource(asm, nameSuffix)) return asm;
            }
            return null;
        }

        private static bool HasResource(System.Reflection.Assembly asm, string nameSuffix)
        {
            try { return asm.GetManifestResourceNames().Any(n => n.EndsWith(nameSuffix, StringComparison.OrdinalIgnoreCase)); }
            catch { return false; }
        }
    }
}
