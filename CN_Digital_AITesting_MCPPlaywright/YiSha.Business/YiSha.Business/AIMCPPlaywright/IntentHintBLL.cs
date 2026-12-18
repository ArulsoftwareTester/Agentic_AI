using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 7)
    ///
    /// BLL for TestCaseEntity.IntentHints / IntentHintObtainedAt / LlmFallbackEligible fields.
    /// Provides read/write methods consumed by:
    ///   - TestCaseController API endpoints (Task 7.6)
    ///   - Harness import_pre_sediment.py via POST /api/testcase/{caseId}/intent-hints (Task 7.5)
    ///   - Frontend TestCasePage "Allow LLM Fallback" toggle (Task 7.6 PATCH endpoint)
    ///
    /// JSON shape stored in TestCaseEntity.IntentHints (nvarchar(max)):
    ///   [
    ///     {
    ///       "step_no": 1,
    ///       "action": "click",
    ///       "target": { ...IntentHint... },
    ///       "llm_fallback_eligible": false,
    ///       "source": "harness_standardize"
    ///     }, ...
    ///   ]
    ///
    /// Backward compatibility:
    ///   - IntentHints == NULL → case not yet harnessed; runtime reports harness_not_run.
    ///   - LlmFallbackEligible default false → IntentDirect only (90% of cases).
    /// </summary>
    public class IntentHintBLL
    {
        private readonly TestCaseService _testCaseService;

        /// <summary>Default production constructor.</summary>
        public IntentHintBLL() : this(new TestCaseService()) { }

        /// <summary>Test seam: allows injecting a mock TestCaseService.</summary>
        internal IntentHintBLL(TestCaseService testCaseService)
        {
            _testCaseService = testCaseService ?? new TestCaseService();
        }

        /// <summary>
        /// Valid provenance values for IntentHintEntry.Source.
        /// Used by UpdateIntentHintsAsync to validate input.
        /// </summary>
        private static readonly HashSet<string> ValidSources = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "harness_standardize",
            "harness_resolver",
            "manual_edit",
            "recording"
        };

        #region Read

        /// <summary>
        /// Read IntentHints for a case, parsed as a strongly-typed list.
        /// Spec: Task 7 SubTask 7.4 — GET /api/testcase/{caseId}/intent-hints.
        /// </summary>
        /// <param name="caseId">TestCaseEntity.Id</param>
        /// <returns>
        /// TData.Data = list of IntentHintEntry (empty list when IntentHints is an empty
        /// JSON array OR NULL — NULL means the case has not been harnessed yet; runtime
        /// reports harness_not_run).
        /// TData.Tag = 0 when case not found or DB error.
        /// </returns>
        public async Task<TData<List<IntentHintEntry>>> GetIntentHintsAsync(long caseId)
        {
            var obj = new TData<List<IntentHintEntry>>();
            if (caseId <= 0)
            {
                obj.Tag = 0;
                obj.Message = "caseId must be positive";
                return obj;
            }

            try
            {
                var entity = await _testCaseService.GetEntity(caseId);
                if (entity == null)
                {
                    obj.Tag = 0;
                    obj.Message = $"TestCaseEntity not found: id={caseId}";
                    return obj;
                }

                /* NULL IntentHints = case not yet harnessed; runtime reports harness_not_run.
                 * Spec: unify-harness-update-flow-and-promote-intenthint Task 5 — the
                 * TSC synthesis fallback is removed. Callers must run harness
                 * standardize first to populate the IntentHints column. */
                if (string.IsNullOrEmpty(entity.IntentHints))
                {
                    obj.Tag = 1;
                    obj.Data = new List<IntentHintEntry>();
                    obj.Message = "IntentHints is NULL — case needs harness standardize";
                    LogHelper.Info($"[IntentHintBLL] GetIntentHintsAsync caseId={caseId} — IntentHints NULL, returning empty list (case needs harness standardize)");
                    return obj;
                }

                var entries = JsonConvert.DeserializeObject<List<IntentHintEntry>>(entity.IntentHints);
                obj.Tag = 1;
                obj.Data = entries ?? new List<IntentHintEntry>();
                return obj;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = $"Failed to read IntentHints: {ex.Message}";
                LogHelper.Error($"[IntentHintBLL] GetIntentHintsAsync caseId={caseId} failed: {ex}");
                return obj;
            }
        }

        /// <summary>
        /// Read raw IntentHints JSON + ObtainedAt + LlmFallbackEligible for a case.
        /// Used by runtime IntentHintLoader (Task 8) to detect data source (db vs legacy_file).
        /// </summary>
        public async Task<TData<TestCaseEntity>> GetTestCaseWithIntentHintsAsync(long caseId)
        {
            var obj = new TData<TestCaseEntity>();
            if (caseId <= 0)
            {
                obj.Tag = 0;
                obj.Message = "caseId must be positive";
                return obj;
            }

            try
            {
                var entity = await _testCaseService.GetEntity(caseId);
                if (entity == null)
                {
                    obj.Tag = 0;
                    obj.Message = $"TestCaseEntity not found: id={caseId}";
                    return obj;
                }

                obj.Tag = 1;
                obj.Data = entity;
                return obj;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = $"Failed to read TestCaseEntity: {ex.Message}";
                LogHelper.Error($"[IntentHintBLL] GetTestCaseWithIntentHintsAsync caseId={caseId} failed: {ex}");
                return obj;
            }
        }

        #endregion

        #region Write

        /// <summary>
        /// Persist IntentHints JSON + ObtainedAt timestamp for a case.
        /// Spec: Task 7 SubTask 7.4 — POST /api/testcase/{caseId}/intent-hints (called by harness).
        ///
        /// Side effects:
        ///   - Updates TestCaseEntity.IntentHints (nvarchar max)
        ///   - Updates TestCaseEntity.IntentHintObtainedAt (case-level harness timestamp)
        ///   - Updates TestCaseEntity.LlmFallbackEligible (aggregate: ANY step eligible=true → case-level true)
        /// </summary>
        /// <param name="caseId">TestCaseEntity.Id</param>
        /// <param name="intentHintsJson">Pre-serialized IntentHintEntry[] JSON. Caller is responsible for shape.</param>
        /// <param name="obtainedAt">Harness run timestamp (UTC recommended for consistency).</param>
        /// <param name="source">Provenance tag for log message (harness_standardize / harness_resolver / manual_edit / recording).</param>
        /// <returns>TData.Data = number of rows affected (1 = success, 0 = case not found / deleted).</returns>
        public async Task<TData<int>> UpdateIntentHintsAsync(long caseId, string intentHintsJson, DateTime obtainedAt, string source = "harness_standardize")
        {
            var obj = new TData<int>();
            if (caseId <= 0)
            {
                obj.Tag = 0;
                obj.Message = "caseId must be positive";
                return obj;
            }
            if (obtainedAt == default(DateTime))
            {
                obj.Tag = 0;
                obj.Message = "obtainedAt must be set";
                return obj;
            }
            if (string.IsNullOrEmpty(source) || !ValidSources.Contains(source))
            {
                obj.Tag = 0;
                obj.Message = $"source must be one of: {string.Join(", ", ValidSources)}";
                return obj;
            }

            try
            {
                /* Pre-validate JSON shape. Empty array "[]" is valid (case with 0 harnessed steps).
                 * NULL json is allowed (clears IntentHints). */
                bool caseLevelEligible = false;
                if (!string.IsNullOrEmpty(intentHintsJson))
                {
                    try
                    {
                        var entries = JsonConvert.DeserializeObject<List<IntentHintEntry>>(intentHintsJson);
                        if (entries != null && entries.Count > 0)
                        {
                            /* Aggregate per-step eligible → case-level. Mirrors spec "标记同步规则":
                             * harness writes per-step flags, case-level flag is ANY-true aggregate. */
                            caseLevelEligible = entries.Any(e => e.LlmFallbackEligible);
                        }
                    }
                    catch (Exception parseEx)
                    {
                        obj.Tag = 0;
                        obj.Message = $"intentHintsJson is not valid IntentHintEntry[] JSON: {parseEx.Message}";
                        return obj;
                    }
                }

                /* Atomic update of all 3 fields in one transaction (case-level eligible + JSON + timestamp).
                 * We re-issue SetLlmFallbackEligible after UpdateIntentHintsFields so the aggregate
                 * flag is always in sync with the per-step flags inside the JSON. */
                int rowsAffected = await _testCaseService.UpdateIntentHintsFieldsAsync(caseId, intentHintsJson, obtainedAt);
                if (rowsAffected <= 0)
                {
                    obj.Tag = 0;
                    obj.Message = $"TestCaseEntity not found or deleted: id={caseId}";
                    return obj;
                }

                await _testCaseService.SetLlmFallbackEligibleAsync(caseId, caseLevelEligible);

                obj.Tag = 1;
                obj.Data = rowsAffected;
                obj.Message = $"Updated IntentHints for case {caseId}, steps_source={source}, case_level_eligible={caseLevelEligible}";
                LogHelper.Info($"[IntentHintBLL] Updated IntentHints for case {caseId}, source={source}, obtained_at={obtainedAt:O}, case_level_eligible={caseLevelEligible}");
                return obj;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = $"Failed to update IntentHints: {ex.Message}";
                LogHelper.Error($"[IntentHintBLL] UpdateIntentHintsAsync caseId={caseId} failed: {ex}");
                return obj;
            }
        }

        /// <summary>
        /// Toggle case-level LlmFallbackEligible flag (UI checkbox).
        /// Spec: Task 7 SubTask 7.4 — PATCH /api/testcase/{caseId}/llm-fallback-eligible.
        ///
        /// Per spec "标记同步规则": when user toggles case-level flag, also sync per-step flags
        /// inside IntentHints JSON (batch toggle all steps to the same value).
        /// </summary>
        /// <param name="caseId">TestCaseEntity.Id</param>
        /// <param name="eligible">New case-level flag value.</param>
        public async Task<TData<int>> SetLlmFallbackEligibleAsync(long caseId, bool eligible)
        {
            var obj = new TData<int>();
            if (caseId <= 0)
            {
                obj.Tag = 0;
                obj.Message = "caseId must be positive";
                return obj;
            }

            try
            {
                /* Load entity to sync per-step flags inside IntentHints JSON (if any). */
                var entity = await _testCaseService.GetEntity(caseId);
                if (entity == null)
                {
                    obj.Tag = 0;
                    obj.Message = $"TestCaseEntity not found: id={caseId}";
                    return obj;
                }

                /* If IntentHints has entries, batch-toggle each step's LlmFallbackEligible. */
                if (!string.IsNullOrEmpty(entity.IntentHints))
                {
                    try
                    {
                        var entries = JsonConvert.DeserializeObject<List<IntentHintEntry>>(entity.IntentHints);
                        if (entries != null && entries.Count > 0)
                        {
                            bool changed = false;
                            foreach (var entry in entries)
                            {
                                if (entry.LlmFallbackEligible != eligible)
                                {
                                    entry.LlmFallbackEligible = eligible;
                                    changed = true;
                                }
                            }
                            if (changed)
                            {
                                var updatedJson = JsonConvert.SerializeObject(entries);
                                await _testCaseService.UpdateIntentHintsFieldsAsync(caseId, updatedJson, entity.IntentHintObtainedAt ?? DateTime.UtcNow);
                            }
                        }
                    }
                    catch (Exception parseEx)
                    {
                        /* JSON parse failure should NOT block the case-level toggle (the flag is the
                         * authoritative filter for runtime; JSON sync is a convenience for UI display).
                         * Log and continue. */
                        LogHelper.Warn($"[IntentHintBLL] SetLlmFallbackEligibleAsync: failed to sync per-step flags in IntentHints JSON (caseId={caseId}): {parseEx.Message}");
                    }
                }

                int rowsAffected = await _testCaseService.SetLlmFallbackEligibleAsync(caseId, eligible);
                obj.Tag = 1;
                obj.Data = rowsAffected;
                obj.Message = $"Set LlmFallbackEligible={eligible} for case {caseId}";
                LogHelper.Info($"[IntentHintBLL] SetLlmFallbackEligibleAsync caseId={caseId} eligible={eligible} rowsAffected={rowsAffected}");
                return obj;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = $"Failed to set LlmFallbackEligible: {ex.Message}";
                LogHelper.Error($"[IntentHintBLL] SetLlmFallbackEligibleAsync caseId={caseId} failed: {ex}");
                return obj;
            }
        }

        #endregion

        #region Query

        /// <summary>
        /// Query cases ordered by IntentHintObtainedAt.
        /// Spec: Task 7 SubTask 7.4 — GET /api/testcase/by-harness-time?projectId=&order=desc.
        /// Used by UI to show "most recently harnessed" cases first.
        /// </summary>
        public async Task<TData<List<TestCaseEntity>>> GetCasesByHarnessTimeAsync(long? projectId, string sortOrder = "desc")
        {
            var obj = new TData<List<TestCaseEntity>>();
            try
            {
                obj.Data = await _testCaseService.GetCasesByHarnessTimeAsync(projectId, sortOrder);
                obj.Total = obj.Data?.Count ?? 0;
                obj.Tag = 1;
                return obj;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = $"Failed to query cases by harness time: {ex.Message}";
                LogHelper.Error($"[IntentHintBLL] GetCasesByHarnessTimeAsync failed: {ex}");
                return obj;
            }
        }

        /// <summary>
        /// Query cases filtered by LlmFallbackEligible flag.
        /// Spec: Task 7 SubTask 7.4 — GET /api/testcase/by-llm-eligible?projectId=&eligible=true.
        /// Used by UI filter "show me cases that allow LLM fallback".
        /// </summary>
        public async Task<TData<List<TestCaseEntity>>> GetCasesByLlmEligibleAsync(long? projectId, bool eligible)
        {
            var obj = new TData<List<TestCaseEntity>>();
            try
            {
                obj.Data = await _testCaseService.GetCasesByLlmEligibleAsync(projectId, eligible);
                obj.Total = obj.Data?.Count ?? 0;
                obj.Tag = 1;
                return obj;
            }
            catch (Exception ex)
            {
                obj.Tag = 0;
                obj.Message = $"Failed to query cases by LLM eligible: {ex.Message}";
                LogHelper.Error($"[IntentHintBLL] GetCasesByLlmEligibleAsync failed: {ex}");
                return obj;
            }
        }

        #endregion
    }
}
