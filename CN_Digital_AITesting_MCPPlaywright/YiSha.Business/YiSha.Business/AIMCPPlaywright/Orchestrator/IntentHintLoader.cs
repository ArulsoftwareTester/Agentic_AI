using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: unify-harness-update-flow-and-promote-intenthint (Task 6)
    ///
    /// Central loader that applies runtime IntentHint data from the DB.
    ///
    /// Single source: "db" — IntentHint is read from TestCaseEntity.IntentHints
    /// (DB column populated by harness standardize + resolver stages). The
    /// per-step Target JSON is applied onto each TestStep.IntentHint field so
    /// downstream consumers (PrefetchLayer1Router / IntentDirect /
    /// VerifyIntentBuilder) transparently read DB data.
    /// Spec: "IntentHint 的'单一数据源'是 TestCaseEntity.IntentHints"
    ///
    /// The legacy "legacy_llm" and "legacy_file" modes have been removed
    /// (Spec Task 6). When IntentHints is NULL/empty or the case is not
    /// found, the loader returns SourceEmpty; the caller converts this into
    /// a harness_not_run error. The runtime no longer falls back to LLM
    /// standardize.
    /// P-Fix-QualityGatePerStepSkip (2026-09-24): a single entry failing
    /// quality validation no longer drops the whole case's hints — failed
    /// entries are skipped in place and SourceEmpty is returned only when
    /// ALL entries fail.
    ///
    /// Logging contract (consumed by Step -1 of case-fail-diagnostic-sop.md):
    ///   [IntentHintLoader] Source=db (case_id={id}, obtained_at={ts}, steps_total=N, steps_applied=M, case_level_llm_eligible={bool})
    ///   [IntentHintLoader] Source=empty (case_id={id}, reason=...)
    ///
    /// Why a separate class (not inline in OrchestratorPhaseExecutor):
    ///   - Single responsibility: this class only decides source + applies.
    ///   - Testable in isolation (mock IntentHintBLL).
    ///   - Same instance is reused by OrchestratorEngine (Run From Start
    ///     skip-LLM decision) and OrchestratorPhaseExecutor (apply to steps).
    /// </summary>
    public class IntentHintLoader
    {
        /// <summary>Source value: IntentHints read from DB column and applied.</summary>
        public const string SourceDb = "db";

        /// <summary>
        /// Source string returned by <see cref="ApplyDbIntentHintsAsync"/> when DB
        /// IntentHints are NULL/empty, ALL entries fail quality validation, or the
        /// case is not found. Caller converts this into a harness_not_run error (the
        /// runtime no longer falls back to LLM standardize — Spec Task 6).
        /// </summary>
        public const string SourceEmpty = "empty";

        /// <summary>
        /// P-Fix-StandardizerVersionGate (2026-09-11): the expected version of
        /// the Python batch_standardizer guard set. Bump whenever a standardizer
        /// guard upgrade changes hint semantics (see STANDARDIZER_VERSION in
        /// batch_standardizer.py — the Python side stamps this value into every
        /// persisted entry's Target as "standardizer_version").
        ///
        /// Version history:
        ///   1 — initial stamp (pre-mechanism hints have NO stamp → lenient)
        ///   2 — toast degraded form + carry-over validation + stale polarity repair
        /// </summary>
        public const int CurrentStandardizerVersion = 2;

        /// <summary>
        /// P-Fix-StandardizerVersionGate (2026-09-11): true when any persisted
        /// hint entry was stamped by an OLDER standardizer version. The engine
        /// treats this like case-edit staleness (needsStandardization=true →
        /// Task 15.2 harness delegation refreshes the hints before execution),
        /// closing the exe-3 gap: a guard upgrade never touches BaseModifyTime,
        /// so version-less staleness detection kept executing outdated hints
        /// until an operator ran hint_refresh_sweep.py by hand.
        ///
        /// Lenient policy: entries WITHOUT a version stamp (pre-mechanism /
        /// harness_dna) do NOT count as stale — the one-time backlog is
        /// handled by hint_refresh_sweep.py; invalid JSON → false (the
        /// quality gate reports it separately).
        /// </summary>
        public static bool IsHintVersionStale(string intentHintsJson)
        {
            if (string.IsNullOrWhiteSpace(intentHintsJson))
            {
                return false;
            }

            JArray entries;
            try
            {
                entries = JArray.Parse(intentHintsJson);
            }
            catch (Exception)
            {
                /* Malformed column is the quality gate's job to report;
                 * the version gate must not double-punish with staleness. */
                return false;
            }

            foreach (var entry in entries)
            {
                var target = entry?["Target"] as JObject;
                var version = target?["standardizer_version"]?.Value<int?>();
                if (version.HasValue && version.Value < CurrentStandardizerVersion)
                {
                    return true;
                }
            }

            return false;
        }

        private readonly IntentHintBLL _intentHintBll;

        /* Quality check is always on (Spec Task 6: IntentHintQualityCheck +
         * IntentHintFallbackOnLowQuality config keys removed). When an entry
         * fails quality validation, the loader returns SourceEmpty instead of
         * falling back to LLM standardize. */
        private readonly bool _qualityCheckEnabled;

        /// <summary>
        /// Default production constructor.
        /// Spec Task 6: legacy_llm/legacy_file modes removed — the loader always
        /// operates in db mode. The IConfiguration parameter is retained for
        /// backward compatibility but no longer reads IntentHintSource /
        /// IntentHintQualityCheck / IntentHintFallbackOnLowQuality.
        /// </summary>
        public IntentHintLoader(Microsoft.Extensions.Configuration.IConfiguration configuration)
            : this(null, null)
        {
        }

        /// <summary>
        /// Constructor with explicit feature flag value (retained for backward
        /// compatibility with OrchestratorEngine + tests). Spec Task 6: the
        /// flag is ignored — the loader always operates in db mode.
        /// </summary>
        /// <param name="featureFlag">Ignored (db mode is always on).</param>
        public IntentHintLoader(string featureFlag) : this(featureFlag, null) { }

        /// <summary>Test seam: inject mock IntentHintBLL.</summary>
        internal IntentHintLoader(string featureFlag, IntentHintBLL bll) : this(featureFlag, bll, true, false) { }

        /// <summary>
        /// Full constructor (retained for backward compatibility with
        /// OrchestratorEngine which passes the now-removed config keys).
        /// Spec Task 6: featureFlag and fallbackOnLowQuality are ignored.
        /// qualityCheckEnabled is always true (quality check stays on).
        /// </summary>
        internal IntentHintLoader(
            string featureFlag,
            IntentHintBLL bll,
            bool qualityCheckEnabled,
            bool fallbackOnLowQuality)
        {
            _intentHintBll = bll ?? new IntentHintBLL();
            _qualityCheckEnabled = true; // always on (Spec Task 6)
        }

        /// <summary>
        /// Always true (Spec Task 6: legacy_llm mode removed, loader always db).
        /// </summary>
        public bool IsDbSource => true;

        /// <summary>
        /// Apply DB IntentHints onto parsed TestSteps.
        ///
        /// Behavior:
        ///   - DB has IntentHints JSON: override each step's IntentHint field
        ///     with the per-step Target JSON. RecordIntentHint is NEVER
        ///     overwritten (immutable recorder data).
        ///   - DB has no IntentHints (NULL/empty/case not found) OR quality
        ///     validation fails: return SourceEmpty. The caller converts this
        ///     into a harness_not_run error. The runtime no longer falls back
        ///     to LLM standardize (Spec Task 6).
        ///
        /// Spec: Task 8 SubTask 8.3/8.4/8.5 — single insertion covers
        /// PrefetchLayer1Router (A3), IntentDirect (A4), VerifyIntentBuilder (A7)
        /// because all three consume step.ParsedIntentHint (which reads
        /// step.IntentHint). Overriding step.IntentHint at parse time makes
        /// downstream consumers transparently read DB data.
        /// </summary>
        /// <param name="steps">Steps parsed from TestStepComplete JSON. May be empty.</param>
        /// <param name="caseId">TestCaseEntity.Id — used to query DB IntentHints.</param>
        /// <param name="variableReplacer">Optional: function that applies runtime variable
        /// replacement (user vars + builtins like {timestamp}) to a JSON string.
        /// When provided, applied to each step.IntentHint AFTER DB overwrite so that
        /// placeholders stored in the DB IntentHints column (populated at harness
        /// time, before runtime values exist) are resolved at execution time.
        /// Bug E fix: without this, IntentHintLoader overwrites the already-replaced
        /// step.IntentHint (from testStepComplete variable replacement) with raw DB
        /// data containing literal {timestamp}, causing IntentDirect/PrefetchLayer1Router
        /// to read unreplaced placeholders.</param>
        /// <returns>
        /// The source actually used: "db" (IntentHints applied; quality-failed
        /// entries are skipped in place — see P-Fix-QualityGatePerStepSkip) or
        /// "empty" (IntentHints NULL/empty, case not found, or ALL entries
        /// failed quality check — caller converts to harness_not_run).
        /// Caller may log/trace this for diagnostics.
        /// </returns>
        /// <remarks>
        /// Marked internal (not public) because TestStep is an internal class.
        /// Production callers (OrchestratorPhaseExecutor) live in the same assembly;
        /// the test project accesses it via InternalsVisibleTo("YiSha.BusinessTest").
        /// </remarks>
        internal async Task<string> ApplyDbIntentHintsAsync(
            List<TestStep> steps,
            long caseId,
            Func<string, string> variableReplacer = null)
        {
            if (steps == null || steps.Count == 0)
            {
                /* Nothing to apply to. Don't log here — caller can decide. */
                return SourceEmpty;
            }

            try
            {
                var result = await _intentHintBll.GetTestCaseWithIntentHintsAsync(caseId);
                if (result?.Tag != 1 || result.Data == null)
                {
                    LogHelper.Info(
                        $"[IntentHintLoader] Source=empty (case_id={caseId}, " +
                        $"reason=case_not_found_or_db_error)");
                    return SourceEmpty;
                }

                var entity = result.Data;
                if (string.IsNullOrEmpty(entity.IntentHints))
                {
                    LogHelper.Info(
                        $"[IntentHintLoader] Source=empty (case_id={caseId}, " +
                        $"reason=null_intent_hints, obtained_at=null, case needs harness standardize)");
                    return SourceEmpty;
                }

                List<IntentHintEntry> entries;
                try
                {
                    entries = JsonConvert.DeserializeObject<List<IntentHintEntry>>(entity.IntentHints);
                }
                catch (Exception parseEx)
                {
                    LogHelper.Warn(
                        $"[IntentHintLoader] Source=empty (case_id={caseId}, " +
                        $"reason=json_parse_error: {parseEx.Message})");
                    return SourceEmpty;
                }

                if (entries == null || entries.Count == 0)
                {
                    LogHelper.Info(
                        $"[IntentHintLoader] Source=empty (case_id={caseId}, " +
                        $"reason=empty_entries_array)");
                    return SourceEmpty;
                }

                /* P-Fix-DnaLoadSanitize (batch 2026-08-30 17:19, 6 cases):
                 * DB IntentHints may carry PERSISTED DNA pollution — an earlier
                 * mis-restore (before the P-Fix-DnaRestorePollutionGuard gates in
                 * OrchestratorEngine.RestoreDnaIdInIntentHints) injected
                 * dna_id=project_selector into an unrelated menu-navigation step
                 * (e.g., Step2 click 'Capability Insights') and wrote it back to
                 * TestCaseEntity.IntentHints. Every subsequent run reads the
                 * polluted column directly — the restore-time gates never fire
                 * because dna_id is already present.
                 * Effect at execution: ProjectSelector hijacks the Step2 click,
                 * navigates to /home?refresh=<ts>, and Step3's fill dies with
                 * FORM_NOT_OPEN (actual page label 'Home', expected
                 * /capability-insights).
                 * Fix: sanitize at load time — a project_selector DNA entry is
                 * only valid on a navigator-looking step (label matches
                 * 'project navigator', label equals dna_params.project_name, or
                 * action is 'select'). Misaligned entries are stripped in-memory
                 * so the polluted DB data self-heals at runtime. Mirrors the
                 * source-entry gate in RestoreDnaIdInIntentHints. */
                int strippedDna = SanitizeProjectSelectorDna(entries, caseId);

                /* P-Fix-ClickTargetFieldScrub (batch 2026-08-30 18:01, case
                 * 1013725836840407040): a click step's Target carried
                 * "value": "" and "expected": false (leftovers from the old
                 * harness_dna_restored era). The deterministic template path is
                 * immune (_btn_text = value or label), but the LLM workflow
                 * formatting path ("Workflow formatted prompt words") read the
                 * raw hint JSON and mis-took `expected: false` as the button
                 * label → runtime error "Button 'false' not found in form".
                 * Fix: for NON-verify actions strip `expected` and empty-string
                 * `value` from the Target at load time. Verify steps keep both
                 * (expected true/false is their assertion semantics). */
                int scrubbedTargets = SanitizeNonVerifyTargetFields(entries, caseId);

                var byStepNo = entries
                    .Where(e => e != null && e.StepNo > 0 && e.Target != null)
                    .ToDictionary(e => e.StepNo);

                /* Quality check is always on (Spec Task 6). Validate each DB
                 * IntentHintEntry's Target JSON for required fields BEFORE
                 * applying.
                 *
                 * P-Fix-QualityGatePerStepSkip (2026-09-24): POLICY CHANGE from
                 * all-or-nothing to per-step skip. The previous policy returned
                 * SourceEmpty (dropping EVERY step's DB hint) when ANY single
                 * entry failed quality check. Evidence — case 1022268399734099968
                 * "File List-1" (11 steps), runs at 07:56/11:58/14:42 on
                 * 2026-09-24: step 6's harness hint is an input click with NO
                 * label/value/dna_id, so the whole case lost its hints —
                 * including step 1's perfectly good navigate hint. Runtime text
                 * inference then degraded step 1 to click '导航栏' → "Menu item
                 * '导航栏' not found" → 4/28 suite result flat across three
                 * re-runs. One weak entry poisoned ten good ones.
                 *
                 * New policy: quality-failed entries are SKIPPED IN PLACE — the
                 * step keeps whatever hint came from TestStepComplete (the same
                 * degraded path that step would take under all-or-nothing
                 * anyway), while every passing entry still gets its DB hint.
                 * If ALL entries fail, SourceEmpty is still returned (preserves
                 * the harness_not_run contract for a fully-unusable hint set).
                 *
                 * RecordIntentHint is NOT touched here (immutability preserved).
                 * The check runs on entry.Target (DB-persisted Target JSON),
                 * not on step.IntentHint (which may already have DNA fields
                 * injected by ReinjectDnaFields). */
                var qualityFailed = new Dictionary<int, string>();
                if (_qualityCheckEnabled)
                {
                    foreach (var kvp in byStepNo)
                    {
                        var (isOk, reason) = ValidateIntentHintQuality(kvp.Value.Target);
                        if (!isOk)
                        {
                            qualityFailed[kvp.Key] = reason;
                        }
                    }
                    if (qualityFailed.Count > 0)
                    {
                        var failedSummary = string.Join(
                            ", ", qualityFailed.Select(kv => $"step_no={kv.Key}:{kv.Value}"));
                        LogHelper.Warn(
                            $"[IntentHintLoader] Source=partial (case_id={caseId}, " +
                            $"quality_check_failed_entries_skipped: {failedSummary})");
                    }
                }

                int applied = 0;
                int skippedNotInDb = 0;
                int skippedQuality = 0;
                foreach (var step in steps)
                {
                    if (step == null || step.StepNo <= 0) continue;
                    if (!byStepNo.TryGetValue(step.StepNo, out var entry))
                    {
                        skippedNotInDb++;
                        LogHelper.Debug(
                            $"[IntentHintLoader] Step {step.StepNo}: NOT IN DB IntentHints " +
                            $"(will use TestStepComplete intent_hint as-is, " +
                            $"relying on ReinjectDnaFields for dna_id)");
                        continue;
                    }
                    if (qualityFailed.TryGetValue(step.StepNo, out var failReason))
                    {
                        skippedQuality++;
                        LogHelper.Info(
                            $"[IntentHintLoader] Step {step.StepNo}: quality-failed DB hint " +
                            $"SKIPPED (reason={failReason}; step keeps its TestStepComplete " +
                            $"hint, per-step runtime fallback applies)");
                        continue;
                    }

                    var targetJson = entry.Target.ToString(Formatting.None);
                    if (string.IsNullOrEmpty(targetJson))
                    {
                        LogHelper.Debug(
                            $"[IntentHintLoader] Step {step.StepNo}: empty Target JSON in DB");
                        continue;
                    }

                    /* Override IntentHint with DB-persisted Target JSON.
                     * IntentHintParser handles both flat and nested target shapes.
                     * RecordIntentHint is intentionally NOT touched — recorder
                     * data is immutable and survives standardization.
                     *
                     * P-Fix-DnaPreserve: Preserve DNA fields (dna_id / dna_params /
                     * fallback_ead_alias) from the existing step.IntentHint (which
                     * OrchestratorEngine.ReinjectDnaFields populated from action
                     * text patterns in TestStepComplete). DB IntentHints column is
                     * the LLM standardize output and does NOT include DNA fields
                     * (the standardize prompt does not document dna_id). Without
                     * this preservation, the IntentHintLoader overwrite would
                     * discard DNA fields, causing structured_intent_executor to
                     * skip the 5a DNA path and fall through to the normal path.
                     *
                     * Evidence: runGuid=ad6fce51 Step1 "Select 'Testing Coworker'
                     * in project navigator" — DnaReinject restored dna_id=
                     * project_selector into TestStepComplete, but IntentHintLoader
                     * overwrote step.IntentHint with DB IntentHints (action=
                     * navigate, no dna_id). The DNA path was skipped, falling
                     * through to _navigate_menu("project navigator") which failed
                     * because no menu item has that label. */
                    var mergedJson = MergeDnaFieldsFromExisting(targetJson, step.IntentHint);
                    /* Spec: case-generation-pipeline-end-to-end-audit Rule 4 —
                     * Label Consistency Validator. Non-blocking: auto-fixes
                     * intent_hint.label to match the action's quoted text.
                     * Called after MergeDnaFieldsFromExisting so DNA fields
                     * are preserved first, then label drift is corrected.
                     * On any parse failure or missing quoted text, returns
                     * the merged JSON unchanged (regression-safe). */
                    var validatedJson = ValidateLabelConsistency(step.Action, mergedJson);

                    /* P-Fix-DynamicValueStaleHint (2026-09-15): ValidateLabelConsistency
                     * fixes the LOCATOR (label) but leaves the VALUE untouched. When the
                     * DB hint carries a stale resolved dynamic value (see method doc),
                     * the fill executor types the stale value and VarMemory captures it,
                     * poisoning StepVariables and downstream CrossStepAutoLink injection.
                     * Refresh value fields from the runtime-resolved action text here,
                     * BEFORE the variableReplacer block (idempotent: after this rewrite
                     * there is no placeholder left for the replacer to resolve). */
                    validatedJson = ValidateValueConsistency(step.Action, validatedJson);

                    /* Bug E fix: Apply runtime variable replacement to the
                     * DB-persisted IntentHint AFTER overwrite.
                     *
                     * Root cause: The DB IntentHints column is populated at
                     * harness/standardize time, when runtime variables like
                     * {timestamp}, {random}, and user variables ({hq_job})
                     * are stored as literal placeholders (no runtime value
                     * exists yet). At execution time, ReplaceVariablesAsync
                     * replaces these in the testStepComplete STRING — but
                     * IntentHintLoader then OVERWRITES step.IntentHint with
                     * raw DB data, discarding the replacement.
                     *
                     * Fix: When variableReplacer is provided (orchestrator
                     * path), apply it to the validated IntentHint JSON so
                     * intent_hint.value (input/date-picker values) and
                     * intent_hint.expected are resolved before downstream
                     * consumers (IntentDirect / PrefetchLayer1Router /
                     * VerifyIntentBuilder) read them.
                     *
                     * This is idempotent: if no placeholders exist, the
                     * replacer returns the input unchanged. */
                    if (variableReplacer != null && !string.IsNullOrEmpty(validatedJson))
                    {
                        /* Bug E fix: apply runtime variable replacement to the DB
                         * IntentHint. P-Fix-SameSourceTimestamp (2026-09-12): the
                         * replacer resolves builtins through BuiltinVariableManager,
                         * whose per-run memo (SetRunContext(runGuid), activated by
                         * the AutoJob case runner) returns the SAME values that
                         * PreExec_ReplaceVariables resolved into the TSC — so the
                         * fill step and the verify step see one timestamp per run
                         * (P2 triage: dual independent resolutions drifted 7-11s
                         * and vacuous-passed a negative wall assertion). */
                        string replacedIntentHint = variableReplacer(validatedJson);
                        if (!string.Equals(replacedIntentHint, validatedJson, StringComparison.Ordinal))
                        {
                            LogHelper.Info(
                                $"[IntentHintLoader] Step {step.StepNo}: variable replacement applied " +
                                $"to DB IntentHint (before_len={validatedJson.Length}, " +
                                $"after_len={replacedIntentHint.Length})");
                        }
                        step.IntentHint = replacedIntentHint;
                    }
                    else
                    {
                        step.IntentHint = validatedJson;
                    }
                    /* Task 1: propagate per-step LLM fallback eligibility flag
                     * from DB IntentHintEntry to runtime TestStep. Default
                     * False (IntentHintEntry.LlmFallbackEligible defaults to
                     * false). OrchestratorStepExecutor reads this flag at
                     * IntentDirect failure to decide LLM fallback vs diagnostic. */
                    step.LlmFallbackEligible = entry.LlmFallbackEligible;
                    applied++;
                }

                if (applied == 0 && skippedQuality > 0)
                {
                    /* Every DB entry failed quality check — nothing usable.
                     * Preserve the all-failed → SourceEmpty (harness_not_run)
                     * contract from before P-Fix-QualityGatePerStepSkip. */
                    LogHelper.Info(
                        $"[IntentHintLoader] Source=empty (case_id={caseId}, " +
                        $"reason=all_entries_quality_failed, steps_total={steps.Count}, " +
                        $"quality_skipped={skippedQuality})");
                    return SourceEmpty;
                }

                LogHelper.Info(
                    $"[IntentHintLoader] Source=db (case_id={caseId}, " +
                    $"obtained_at={entity.IntentHintObtainedAt:O}, " +
                    $"steps_total={steps.Count}, steps_applied={applied}, " +
                    $"steps_not_in_db={skippedNotInDb}, " +
                    $"quality_skipped={skippedQuality}, " +
                    $"dna_stripped={strippedDna}, " +
                    $"click_targets_scrubbed={scrubbedTargets}, " +
                    $"case_level_llm_eligible={entity.LlmFallbackEligible})");

                return SourceDb;
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[IntentHintLoader] Source=empty (case_id={caseId}, " +
                    $"reason=exception: {ex.Message})");
                return SourceEmpty;
            }
        }

        /// <summary>
        /// P-Fix-DnaLoadSanitize: strip project_selector DNA fields from
        /// entries that do NOT look like a navigator step.
        ///
        /// A project_selector DNA entry is valid ONLY when the step itself is
        /// the project navigator step:
        ///   - label matches /project\s*navigator/i, OR
        ///   - label equals dna_params.project_name (e.g., 'Testing Coworker'), OR
        ///   - the step action is 'select'
        ///
        /// This mirrors the DNA source-entry gate in
        /// OrchestratorEngine.RestoreDnaIdInIntentHints (P-Fix-DnaRestorePollutionGuard)
        /// but runs at LOAD time so DB-persisted pollution (written before the
        /// restore-time gates existed) self-heals on every run.
        ///
        /// Only dna_id=project_selector is sanitized — it is the only DNA
        /// pattern still injected (see MatchDnaPattern); other dna_id values
        /// are left untouched (conservative).
        ///
        /// Returns the number of entries whose DNA fields were stripped.
        /// </summary>
        internal static int SanitizeProjectSelectorDna(List<IntentHintEntry> entries, long caseId)
        {
            if (entries == null || entries.Count == 0) return 0;

            int stripped = 0;
            foreach (var entry in entries)
            {
                var target = entry?.Target;
                if (target == null) continue;

                var dnaId = target["dna_id"]?.Value<string>();
                if (!string.Equals(dnaId, "project_selector", StringComparison.OrdinalIgnoreCase))
                    continue;

                var label = target["label"]?.Value<string>() ?? "";
                var action = entry.Action ?? target["action"]?.Value<string>() ?? "";
                var projectName = target["dna_params"]?["project_name"]?.Value<string>() ?? "";

                bool looksLikeNavigator =
                    Regex.IsMatch(label, @"project\s*navigator", RegexOptions.IgnoreCase)
                    || (!string.IsNullOrEmpty(projectName)
                        && string.Equals(label, projectName, StringComparison.OrdinalIgnoreCase))
                    || string.Equals(action, "select", StringComparison.OrdinalIgnoreCase);

                if (looksLikeNavigator) continue;

                target.Remove("dna_id");
                target.Remove("dna_params");
                target.Remove("fallback_ead_alias");
                stripped++;

                LogHelper.Warn(
                    $"[DnaSanitize] Case {caseId}: StepNo={entry.StepNo} label='{label}' " +
                    $"action='{action}' carried dna_id=project_selector but does not look like " +
                    $"a navigator step — DNA fields stripped (persisted pollution guard)");
            }

            return stripped;
        }

        /// <summary>
        /// P-Fix-ClickTargetFieldScrub: strip `expected` and empty-string `value`
        /// from NON-verify hint targets at load time.
        ///
        /// Evidence (batch 2026-08-30 18:01, case 1013725836840407040): a click
        /// target carried {"label":"Add Account","value":"","expected":false}.
        /// The deterministic template path resolves _btn_text = value or label
        /// (immune), but the LLM workflow formatting path reads the raw hint
        /// JSON and mis-took `expected: false` as the button label, producing
        /// "Button 'false' not found in form".
        ///
        /// Semantics: `expected` is assertion state — only meaningful on verify
        /// steps. Empty `value` on click/navigate/fill targets is noise from
        /// the old harness_dna_restored era. Verify steps are left untouched.
        ///
        /// Returns the number of entries whose Target was scrubbed.
        /// </summary>
        internal static int SanitizeNonVerifyTargetFields(List<IntentHintEntry> entries, long caseId)
        {
            if (entries == null || entries.Count == 0) return 0;

            int scrubbed = 0;
            foreach (var entry in entries)
            {
                var target = entry?.Target as JObject;
                if (target == null) continue;

                var action = (entry.Action ?? target["action"]?.Value<string>() ?? "")
                    .ToLowerInvariant();
                if (action == "verify") continue;

                bool changed = false;
                if (target["expected"] != null)
                {
                    target.Remove("expected");
                    changed = true;
                }
                if (target["value"] != null
                    && target["value"].Type == JTokenType.String
                    && string.IsNullOrEmpty(target["value"].Value<string>()))
                {
                    target.Remove("value");
                    changed = true;
                }

                if (changed)
                {
                    scrubbed++;
                    LogHelper.Info(
                        $"[TargetScrub] Case {caseId}: StepNo={entry.StepNo} action='{action}' " +
                        $"target carried expected/empty-value on a non-verify step — stripped");
                }
            }

            return scrubbed;
        }

        /// <summary>
        /// Task 2 SubTask 2.1: Validate the quality of a DB-persisted
        /// IntentHintEntry.Target JSON before applying it to a TestStep.
        ///
        /// Returns (IsOk=true, Reason=null) when the entry has all required
        /// fields; otherwise returns (IsOk=false, Reason="missing_field:{field}").
        ///
        /// Required fields (per task spec):
        ///   - action (any non-empty value)
        ///   - target.type (any non-empty value; supports flat target_type
        ///     and nested target.type / Target.Type forms — mirrors
        ///     IntentHintParser's path resolution)
        ///   - label OR value (at least one must be present; both flat and
        ///     nested semantic_locator.label paths are checked)
        ///
        /// Navigate step special check:
        ///   - When action=="navigate", wait_navigation field must be present
        ///     (null/missing is a failure — the navigate step cannot signal
        ///     completion without it).
        ///
        /// Low-quality marker (informational, does NOT cause failure):
        ///   - action=="click" AND context=="menu" — possibly legacy harness
        ///     field. Logged as a warning so the operator can investigate,
        ///     but does not trigger fallback (the entry may still be valid
        ///     if all required fields are present).
        ///
        /// Uses IntentHintParser to handle flat/nested/PascalCase JSON
        /// shapes consistently with the rest of the codebase. On parse
        /// failure, returns IsOk=false with reason="missing_field:target_parse_failed"
        /// (regression-safe: caller's fallback path handles it).
        /// </summary>
        /// <param name="target">DB-persisted Target JSON (JObject from
        /// IntentHintEntry.Target).</param>
        /// <returns>
        /// (IsOk, Reason) tuple. Reason is null when IsOk=true.
        /// Reason format: "missing_field:{field_name}".
        /// </returns>
        private static (bool IsOk, string Reason) ValidateIntentHintQuality(JObject target)
        {
            if (target == null)
            {
                return (false, "missing_field:target");
            }

            string targetJson;
            try
            {
                targetJson = target.ToString(Formatting.None);
            }
            catch (Exception)
            {
                return (false, "missing_field:target_serialize_failed");
            }

            if (string.IsNullOrEmpty(targetJson))
            {
                return (false, "missing_field:target_empty");
            }

            /* Use IntentHintParser to handle flat/nested/PascalCase shapes
             * consistently with the rest of the codebase. */
            var hint = IntentHintParser.Parse(targetJson);
            if (hint == null)
            {
                return (false, "missing_field:target_parse_failed");
            }

            // Required field: action
            if (string.IsNullOrWhiteSpace(hint.Action))
            {
                return (false, "missing_field:action");
            }

            // Required field: target.type — UNLESS dna_id is present.
            // P-Fix-DnaAwareQuality (2026-08-18): harness-generated intent_hints
            // for "select" actions (e.g., project_selector) put dna_id at the
            // top level of the Target JSON (no nested target sub-object, no
            // target.type). The DNA registry already provides a complete
            // localization_strategy for these entries (L3_dropdown_chained,
            // L1_container_anchor, etc.), making target_type redundant.
            //
            // Without this exemption, 100% of cases fail quality check on
            // step 1 (project_selector) and fall back to LLM
            // (Source=db_fallback_llm), bypassing all DNA registry work.
            // Evidence: batch run with 296 cases — every case had
            // "reason=missing_field:target.type, step_no=1" in
            // IntentHintLoader logs.
            if (string.IsNullOrWhiteSpace(hint.TargetType) && string.IsNullOrWhiteSpace(hint.DnaId))
            {
                return (false, "missing_field:target.type");
            }

            // Required field: label OR value — UNLESS dna_id is present.
            // Same rationale as above: DNA registry's dna_params may carry
            // target_text_pattern / project_name / project_id instead of a
            // flat label. Rejecting these would defeat the DNA-first design.
            //
            // P-Fix-ToastVerifyQualityGate (2026-09-11): a toast verify hint is
            // LABEL-LESS BY DESIGN — target_type=toast locates via the engine's
            // CSS toast detection and its semantics live in the assertion block
            // ({operator: visible|disappears}). Requiring label/value rejected
            // the WHOLE case's hints (all-or-nothing SourceEmpty), so the
            // runtime silently fell back to the TSC skeleton text and executed
            // a degraded text-verify with empty expected → "Text verify
            // requires non-empty expected text" (ASSERTION_INVALID). Evidence:
            // task9d P10 rerun — DB hint was toast+{operator: disappears} yet
            // the executed intent was target_type=text. Exempt verify steps
            // whose semantics are carried by an assertion operator, or toast
            // targets in general.
            bool assertionCarriesSemantics =
                string.Equals(hint.Action, "verify", StringComparison.OrdinalIgnoreCase)
                && (!string.IsNullOrWhiteSpace(
                        (hint.Assertion?["operator"] ?? hint.Assertion?["type"])?.Value<string>())
                    || string.Equals(hint.TargetType, "toast", StringComparison.OrdinalIgnoreCase));
            if (string.IsNullOrWhiteSpace(hint.Label)
                && string.IsNullOrWhiteSpace(hint.Value)
                && hint.ValueLocator == null
                && string.IsNullOrWhiteSpace(hint.DnaId)
                && !assertionCarriesSemantics)
            {
                return (false, "missing_field:label_or_value");
            }

            // Navigate step special check: must have wait_navigation field
            if (string.Equals(hint.Action, "navigate", StringComparison.OrdinalIgnoreCase))
            {
                if (!hint.WaitNavigation.HasValue)
                {
                    return (false, "missing_field:wait_navigation");
                }
            }

            // Low-quality marker (informational only — does NOT cause failure).
            // action=="click" && context=="menu" is possibly a legacy harness
            // field. Log a warning so the operator can investigate, but
            // continue applying — the entry may still be valid.
            if (string.Equals(hint.Action, "click", StringComparison.OrdinalIgnoreCase)
                && string.Equals(hint.Context, "menu", StringComparison.OrdinalIgnoreCase))
            {
                LogHelper.Warn(
                    $"[IntentHintLoader] Low-quality marker: action='click' && " +
                    $"context='menu' (possibly legacy harness field)");
            }

            return (true, null);
        }

        /// <summary>
        /// P-Fix-DnaPreserve: Merge DNA fields (dna_id / dna_params /
        /// fallback_ead_alias) from the existing intent_hint into the new
        /// DB-persisted Target JSON.
        ///
        /// The DB IntentHints column is the LLM standardize output, which
        /// does NOT include DNA fields (the standardize prompt does not
        /// document dna_id). OrchestratorEngine.ReinjectDnaFields populates
        /// DNA fields into TestStepComplete by matching action text patterns
        /// (e.g., "Select 'X' in project navigator" → dna_id=project_selector).
        /// This method preserves those DNA fields when IntentHintLoader
        /// overwrites step.IntentHint with the DB Target JSON.
        ///
        /// Behavior:
        ///   - If newJson already has dna_id (DB-persisted DNA), keep it as-is.
        ///   - If existingJson has dna_id and newJson does not, copy dna_id,
        ///     dna_params, fallback_ead_alias from existing to new.
        ///   - If neither has dna_id, return newJson unchanged.
        ///   - On any parse failure, return newJson unchanged (regression-safe).
        /// </summary>
        /// <param name="newJson">DB-persisted Target JSON (no DNA fields).</param>
        /// <param name="existingJson">Existing step.IntentHint (may have DNA
        /// fields from ReinjectDnaFields).</param>
        /// <returns>Merged JSON string with DNA fields preserved.</returns>
        private static string MergeDnaFieldsFromExisting(string newJson, string existingJson)
        {
            if (string.IsNullOrEmpty(existingJson))
            {
                LogHelper.Debug(
                    $"[DnaMerge] SKIP (existingJson empty, newJson_len={newJson?.Length ?? 0})");
                return newJson;
            }
            if (string.IsNullOrEmpty(newJson))
            {
                LogHelper.Debug(
                    $"[DnaMerge] SKIP (newJson empty)");
                return newJson;
            }

            try
            {
                var newTarget = JObject.Parse(newJson);
                /* If newJson already has dna_id, no merge needed (DB-persisted DNA). */
                if (newTarget["dna_id"] != null)
                {
                    LogHelper.Debug(
                        $"[DnaMerge] SKIP (newJson already has dna_id='{newTarget["dna_id"]}')");
                    return newJson;
                }

                var existingTarget = JObject.Parse(existingJson);
                var existingDnaId = existingTarget["dna_id"];
                if (existingDnaId == null)
                {
                    LogHelper.Debug(
                        $"[DnaMerge] SKIP (existingJson has no dna_id, " +
                        $"newJson_action='{newTarget["action"]}')");
                    return newJson;
                }

                /* Copy DNA fields from existing to new target. */
                newTarget["dna_id"] = existingDnaId;
                var hasParams = existingTarget["dna_params"] != null;
                var hasAlias = existingTarget["fallback_ead_alias"] != null;
                if (hasParams)
                    newTarget["dna_params"] = existingTarget["dna_params"];
                if (hasAlias)
                    newTarget["fallback_ead_alias"] = existingTarget["fallback_ead_alias"];

                LogHelper.Info(
                    $"[DnaMerge] MERGED (dna_id='{existingDnaId}', " +
                    $"has_params={hasParams}, has_alias={hasAlias}, " +
                    $"newJson_action='{newTarget["action"]}')");

                return newTarget.ToString(Formatting.None);
            }
            catch (Exception mergeEx)
            {
                /* Parse failure — return newJson unchanged (regression-safe). */
                LogHelper.Warn(
                    $"[DnaMerge] FAILED (parse error: {mergeEx.Message}, " +
                    $"newJson_len={newJson.Length}, existingJson_len={existingJson.Length})");
                return newJson;
            }
        }

        /// <summary>
        /// Spec: case-generation-pipeline-end-to-end-audit Rule 4 — Label Consistency Validator
        ///
        /// Validates that intent_hint.label matches the quoted text in action.
        /// Non-blocking: on mismatch, rewrites intent_hint.label to match action's quoted text
        /// and logs [IntentHint-Drift] warning. On parse failure, returns original JSON unchanged.
        ///
        /// Background — drift bug: LLM-produced intent_hint.label sometimes does not match
        /// the quoted text in action (e.g., action="Retry clicking the button if popup appears"
        /// but intent_hint.label="Submit" — action never mentions Submit). This validator
        /// auto-fixes intent_hint.label to match the action's quoted text so downstream
        /// consumers (IntentDirect / PrefetchLayer1Router) read a consistent label.
        ///
        /// Label location: IntentHint JSON supports BOTH a flat shape
        /// (top-level "label") and a nested shape ("target.semantic_locator.label")
        /// per IntentHintSchema.FlatToNestedMap. Both are handled.
        ///
        /// Behavior:
        ///   - Extract the label from actionText. Fill actions (harness
        ///     format "Fill '&lt;value&gt;' into the input field with label or
        ///     placeholder '&lt;label&gt;'") extract the quoted text AFTER
        ///     "label or placeholder" (P-Fix-FillLabelExtraction: the value
        ///     occupies the first quoted position); other actions extract the
        ///     first quoted text using regex '([^']+)' (single quotes) OR
        ///     "([^"]+)" (double quotes).
        ///   - No quoted text → log Info "[IntentHint-Drift] action has no quoted
        ///     text, skipping label validation", return intentHintJson unchanged.
        ///   - JSON parse failure → log Warn "[IntentHint-Drift] intent_hint JSON
        ///     parse failed, returning original: {ex.Message}", return original.
        ///   - Label matches quoted text → return intentHintJson unchanged.
        ///   - Label mismatch → log Warn "[IntentHint-Drift] action quoted text
        ///     '{quoted}' != intent_hint.label '{oldLabel}', rewriting label to
        ///     '{quoted}'", rewrite label field, return corrected JSON.
        ///   - Any other exception → log Warn "[IntentHint-Drift] validator error:
        ///     {ex.Message}", return intentHintJson unchanged (regression-safe).
        /// </summary>
        /// <param name="actionText">The action text from TestStepComplete (e.g., "Click 'Submit' button")</param>
        /// <param name="intentHintJson">The intent_hint JSON string to validate/fix</param>
        /// <returns>Corrected intent_hint JSON string (unchanged on parse failure or no quoted text)</returns>
        public static string ValidateLabelConsistency(string actionText, string intentHintJson)
        {
            try
            {
                /* Extract the label from actionText.
                 *
                 * P-Fix-FillLabelExtraction (2026-09-03): fill action text
                 * puts the VALUE in the FIRST quoted position —
                 *   "Fill 'AutoTest-{timestamp}' into the input field with
                 *    label or placeholder 'Strategic Context'"
                 * The old first-quote extraction rewrote intent_hint.label
                 * to the fill VALUE (label='AutoTest-1788386957' after
                 * variable replacement) → runtime failure "Input
                 * 'AutoTest-1788386957' not found" (06:09 batch, case
                 * 1015361058539442176: DB label was correct but the runtime
                 * locator used the corrupted one). For fill actions the
                 * label is the quoted text after "label or placeholder"
                 * (harness generation contract, scenario_templates fill
                 * format); fall back to the LAST quoted string when the
                 * clause is absent (boundary format "Fill 'X' with
                 * boundary value: ..." has a single quote that IS the
                 * label). Click/verify actions keep the first-quote
                 * convention ("Click 'Submit' button"). */
                string quoted = null;
                bool quotedFromClause = false;
                if (!string.IsNullOrEmpty(actionText))
                {
                    bool isFillAction =
                        actionText.TrimStart().StartsWith("Fill", StringComparison.OrdinalIgnoreCase)
                        || actionText.IndexOf("label or placeholder", StringComparison.OrdinalIgnoreCase) >= 0;
                    if (isFillAction)
                    {
                        var clauseMatch = Regex.Match(
                            actionText, "label or placeholder\\s*'([^']+)'",
                            RegexOptions.IgnoreCase);
                        if (clauseMatch.Success && clauseMatch.Groups.Count > 1)
                        {
                            quoted = clauseMatch.Groups[1].Value;
                            quotedFromClause = true;
                        }
                        else
                        {
                            /* P-Fix-ApostropheQuotePairing (2026-09-18): apostrophe-aware
                             * fallback — naive pairing broke on possessive apostrophes. */
                            var allSingle = ExtractQuotedTokens(actionText, includeDoubleQuotes: false);
                            if (allSingle.Count > 0)
                            {
                                quoted = allSingle[allSingle.Count - 1];
                                /* P-Fix-ColumnReferenceNotLabel (2026-09-18): the
                                 * search-filter fill format puts the VALUE first and a
                                 * column reference last:
                                 *   "Fill '{AutoTest-...}' into the search input above
                                 *    the TaskBoardPage table to filter by the 'Due Date'
                                 *    column"
                                 * The last quoted token here is the column name — NOT the
                                 * input label. Rewriting the DB label ("search input above
                                 * the TaskBoardPage table") to the column name makes
                                 * _locate_input miss the toolbar search box (no control is
                                 * labeled "Due Date") → "Input 'Due Date' not found"
                                 * (10 suite-1016737600871866368 cases, 2026-09-18 batch;
                                 * Task/Assignee passed only because the page happened to
                                 * have a control matching those names).
                                 * Guard: when the last quoted token is immediately
                                 * followed by "column" in the text (the "the 'X' column"
                                 * reference pattern), it is a column reference — skip the
                                 * label rewrite and keep the DB label. The boundary format
                                 * ("Fill 'X' with boundary value: ...") has no trailing
                                 * "column" and still rewrites as before. */
                                if (!string.IsNullOrEmpty(quoted) && Regex.IsMatch(
                                        actionText, @"'" + Regex.Escape(quoted) + @"'\s+columns?\b",
                                        RegexOptions.IgnoreCase))
                                {
                                    LogHelper.Info(
                                        $"[IntentHint-Drift] last quoted token '{quoted}' is a " +
                                        $"column reference (\"the '{quoted}' column\"), not a fill " +
                                        $"label — keeping DB label (action='{actionText}')");
                                    return intentHintJson;
                                }
                            }
                        }
                    }
                    if (quoted == null)
                    {
                        quoted = ExtractQuotedTokens(actionText, includeDoubleQuotes: false)
                            .FirstOrDefault();
                        if (quoted == null)
                        {
                            var doubleMatch = Regex.Match(actionText, "\"([^\"]+)\"");
                            if (doubleMatch.Success && doubleMatch.Groups.Count > 1)
                            {
                                quoted = doubleMatch.Groups[1].Value;
                            }
                        }
                    }
                }

                if (string.IsNullOrEmpty(quoted))
                {
                    LogHelper.Info(
                        $"[IntentHint-Drift] action has no quoted text, skipping label validation " +
                        $"(action='{actionText}')");
                    return intentHintJson;
                }

                if (string.IsNullOrEmpty(intentHintJson))
                {
                    /* No intent_hint to validate — nothing to compare/rewrite. */
                    return intentHintJson;
                }

                JObject jo;
                try
                {
                    jo = JObject.Parse(intentHintJson);
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[IntentHint-Drift] intent_hint JSON parse failed, returning original: {ex.Message}");
                    return intentHintJson;
                }

                /* Label can be flat (top-level "label") or nested
                 * (target.semantic_locator.label) per IntentHintSchema. */
                JToken labelToken = jo["label"];
                bool labelIsNested = false;
                if (labelToken == null)
                {
                    /* Cast target to JObject first: if "target" is missing or is
                     * not an object (e.g. a string/array), this yields null
                     * instead of throwing via JToken's base indexer. */
                    var target = jo["target"] as JObject;
                    var semLoc = target?["semantic_locator"] as JObject;
                    labelToken = semLoc?["label"];
                    labelIsNested = true;
                }

                if (labelToken == null)
                {
                    /* No label field in JSON — nothing to validate/rewrite. */
                    return intentHintJson;
                }

                var oldLabel = labelToken.ToString();
                if (string.Equals(oldLabel, quoted, StringComparison.Ordinal))
                {
                    return intentHintJson;
                }

                /* P-Fix-LabelAlreadyInText (2026-09-03): guard the
                 * POSITIONAL quote heuristics (last-quote fallback for fill,
                 * first-quote convention for click/verify) against formats
                 * where they pick the wrong quote — e.g. fill format
                 *   "fill 'Deliverable Type' input with value 'AutoTest-{timestamp}'"
                 * has the label FIRST and the value LAST; the last-quote
                 * fallback grabs the fill VALUE and would rewrite the correct
                 * DB label to the resolved value. If the DB label already
                 * appears verbatim as a quoted string in the action text, the
                 * hint IS consistent with the action — keep it. The guard is
                 * SKIPPED when quoted came from the deterministic
                 * "label or placeholder '...'" clause, because that clause is
                 * the generation contract itself (a corrupted label matching
                 * the fill value MUST still be rewritten — see
                 * ValidateLabel_FillAction_ValueFirstFormat_RewritesCorruptedLabel).
                 * Evidence: batch 1015590441296338944, case 1015552671899324416 —
                 * DB label 'Deliverable Type' correct, runtime label rewritten
                 * to 'AutoTest-1788407642' → "Input 'AutoTest-1788407642' not
                 * found" (3 cases failed this way at 11:55). */
                if (!quotedFromClause && !string.IsNullOrEmpty(oldLabel) && !string.IsNullOrEmpty(actionText))
                {
                    /* P-Fix-ApostropheQuotePairing (2026-09-18): apostrophe-aware
                     * token list — see ExtractQuotedTokens. */
                    var quotedTexts = ExtractQuotedTokens(actionText);
                    if (quotedTexts.Contains(oldLabel, StringComparer.Ordinal))
                    {
                        LogHelper.Info(
                            $"[IntentHint-Drift] label '{oldLabel}' already present in action text — " +
                            $"quote-position heuristic picked '{quoted}'; keeping DB label " +
                            $"(action='{actionText}')");
                        return intentHintJson;
                    }
                }

                LogHelper.Warn(
                    $"[IntentHint-Drift] action quoted text '{quoted}' != intent_hint.label " +
                    $"'{oldLabel}', rewriting label to '{quoted}'");

                if (!labelIsNested)
                {
                    jo["label"] = quoted;
                }
                else
                {
                    var target = jo["target"] as JObject ?? new JObject();
                    var semLoc = target["semantic_locator"] as JObject ?? new JObject();
                    semLoc["label"] = quoted;
                    target["semantic_locator"] = semLoc;
                    jo["target"] = target;
                }

                return jo.ToString(Formatting.None);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[IntentHint-Drift] validator error: {ex.Message}");
                return intentHintJson;
            }
        }

        /// <summary>
        /// P-Fix-DynamicValueStaleHint (2026-09-15): refresh stale dynamic VALUES in the
        /// DB IntentHint from the runtime-resolved action text.
        ///
        /// Problem: the DB IntentHints for fill/select/verify steps may carry a RESOLVED
        /// literal value frozen at a previous run — e.g. hint value 'AutoTest-1789357264'
        /// while the runtime-resolved action text says "Fill 'AutoTest-1789419527' into
        /// ...". The '{timestamp}' placeholder was lost when the hint was sedimented with
        /// an already-resolved value, so variableReplacer has nothing to replace and the
        /// stale value flows downstream:
        ///   1. fill executes typing the STALE value → CapturedValue stale →
        ///      StepVariables["step_N"] stale;
        ///   2. CrossStepAutoLink (VerifyIntentBuilder) injects the stale StepVariables
        ///      into verify expected_values → negative "no row containing X" verifies
        ///      compare a token that can never appear (vacuous pass), positive verifies
        ///      filter on a record from a previous run.
        /// Evidence: runGuid=83f3e830 case 1018770137785962496 (2026-09-15 04:59) —
        /// steps 6/7/8 verified stale tokens from 2026-09-14 11:41.
        ///
        /// Behavior:
        ///   - Collect ALL quoted tokens ('...' / "...") from the RESOLVED action text.
        ///   - If the hint value already appears verbatim → consistent, return unchanged.
        ///   - Else find a token whose SHAPE equals the hint value shape (digit runs and
        ///     '{var}' placeholders collapsed to '#'): 'AutoTest-1789357264' ≡
        ///     'AutoTest-1789419527' ≡ 'AutoTest-{timestamp}'. If found, rewrite flat
        ///     "value" and nested target.value to that token.
        ///   - Shape-UNEQUAL mismatches (genuinely different static values) are NOT
        ///     rewritten — logged for diagnostics, same conservative policy as
        ///     ValidateLabelConsistency.
        ///   - Non-value actions (click/navigate/wait) and parse failures return the
        ///     input unchanged (regression-safe).
        /// Multi-token safety: "Verify the 'Status' column displays 'Completed'" — hint
        /// value 'Completed' is already verbatim in the text → untouched; the first
        /// quoted token ('Status') never hijacks the value.
        /// </summary>
        /// <param name="actionText">Runtime-resolved action text (placeholders already
        /// replaced by PreExec_ReplaceVariables)</param>
        /// <param name="intentHintJson">The intent_hint JSON string to validate/fix</param>
        /// <returns>Corrected intent_hint JSON string (unchanged when consistent)</returns>
        public static string ValidateValueConsistency(string actionText, string intentHintJson)
        {
            try
            {
                if (string.IsNullOrEmpty(actionText) || string.IsNullOrEmpty(intentHintJson))
                    return intentHintJson;

                JObject jo;
                try
                {
                    jo = JObject.Parse(intentHintJson);
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[IntentHint-ValueDrift] intent_hint JSON parse failed, returning original: {ex.Message}");
                    return intentHintJson;
                }

                var action = jo["action"]?.ToString() ?? "";
                var valueActions = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
                {
                    "fill", "select", "input", "enter", "type", "set", "choose", "verify"
                };
                if (!valueActions.Contains(action))
                    return intentHintJson;

                /* Value can be flat (top-level "value") or nested (target.value). */
                JToken valueToken = jo["value"];
                if (valueToken == null)
                    valueToken = (jo["target"] as JObject)?["value"];
                if (valueToken == null)
                    return intentHintJson;

                var oldValue = valueToken.ToString();
                if (string.IsNullOrEmpty(oldValue))
                    return intentHintJson;

                /* Collect ALL quoted tokens from the resolved action text.
                 * P-Fix-ApostropheQuotePairing (2026-09-18): apostrophe-aware
                 * extraction — a possessive apostrophe ("row's") previously
                 * shifted the naive quote pairing so the real value token was
                 * dropped (evidence: P2 Edit batch, hint 'updated_1789685311'
                 * not refreshed against text token 'updated_1789685323',
                 * text_tokens collapsed to [s , " field equals "]). */
                var quotedTexts = ExtractQuotedTokens(actionText);
                if (quotedTexts.Count == 0)
                    return intentHintJson;

                /* Already verbatim in the text → consistent (same guard policy as the
                 * P-Fix-LabelAlreadyInText position guard in the label validator). */
                if (quotedTexts.Contains(oldValue, StringComparer.Ordinal))
                    return intentHintJson;

                /* Shape-equal refresh: find a token that differs only in digit runs /
                 * builtin placeholders from the stale hint value. */
                var oldShape = NormalizeValueShape(oldValue);
                string freshToken = null;
                foreach (var tok in quotedTexts)
                {
                    if (NormalizeValueShape(tok).Equals(oldShape, StringComparison.Ordinal))
                    {
                        freshToken = tok;
                        break;
                    }
                }
                if (freshToken == null)
                {
                    LogHelper.Info(
                        $"[IntentHint-ValueDrift] value mismatch is not shape-equal " +
                        $"(hint='{oldValue}', text_tokens=[{string.Join(", ", quotedTexts)}]) " +
                        $"— not rewriting (action='{action}')");
                    return intentHintJson;
                }

                LogHelper.Warn(
                    $"[IntentHint-ValueDrift] stale dynamic value '{oldValue}' != resolved " +
                    $"action text token '{freshToken}', rewriting value (action='{action}', " +
                    "placeholder lost in sedimented hint, refreshed from per-run text)");

                if (jo["value"] != null)
                    jo["value"] = freshToken;
                var target = jo["target"] as JObject;
                if (target != null && target["value"] != null)
                    target["value"] = freshToken;

                return jo.ToString(Formatting.None);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[IntentHint-ValueDrift] validator error: {ex.Message}");
                return intentHintJson;
            }
        }

        /// <summary>
        /// P-Fix-ApostropheQuotePairing (2026-09-18): extract quoted tokens from an
        /// action text with apostrophe-aware single-quote pairing.
        ///
        /// Problem with the naive pattern <c>'([^']+)'</c>: a possessive apostrophe
        /// acts as a fake opener and shifts every subsequent pairing. For
        ///   "Verify the row's 'Task' field equals 'updated_1789685323'"
        /// the 5 quote chars pair as ('s ') and (' field equals '), leaving the
        /// real value token outside any complete pair → ValidateValueConsistency
        /// found no shape-equal token and kept the stale hint value (9 P2 Edit
        /// cases failed with "Cell text mismatch"), and ValidateLabelConsistency
        /// rewrote the hint label to "s " (trailing-space label drift).
        ///
        /// Rule: an opening single quote must NOT be preceded by a letter (rules
        /// out possessives like row's) and a closing single quote must NOT be
        /// followed by a letter. Double quotes are unaffected (apostrophes are
        /// single-quote only).
        /// </summary>
        /// <param name="actionText">Step action text to scan.</param>
        /// <param name="includeDoubleQuotes">Append double-quoted tokens after the
        /// single-quoted ones (matches the previous singles-then-doubles order).</param>
        private static List<string> ExtractQuotedTokens(string actionText, bool includeDoubleQuotes = true)
        {
            var tokens = new List<string>();
            if (string.IsNullOrEmpty(actionText))
                return tokens;
            foreach (Match m in Regex.Matches(actionText, "(?<![A-Za-z])'([^']+)'(?![A-Za-z])"))
                tokens.Add(m.Groups[1].Value);
            if (includeDoubleQuotes)
            {
                foreach (Match m in Regex.Matches(actionText, "\"([^\"]+)\""))
                    tokens.Add(m.Groups[1].Value);
            }
            return tokens;
        }

        /// <summary>
        /// Collapse a value to its dynamic-token-insensitive shape: '{var}' builtin
        /// placeholders and digit runs each become '#'. Used by ValidateValueConsistency
        /// to detect a stale dynamic resolution ('AutoTest-1789357264' ≡
        /// 'AutoTest-1789419527' ≡ 'AutoTest-{timestamp}' → all 'AutoTest-#').
        /// </summary>
        private static string NormalizeValueShape(string value)
        {
            if (string.IsNullOrEmpty(value)) return value ?? "";
            var collapsed = Regex.Replace(value, @"\{\s*[a-zA-Z_][a-zA-Z0-9_]*\s*\}", "#");
            collapsed = Regex.Replace(collapsed, @"\d+", "#");
            return collapsed;
        }
    }
}
