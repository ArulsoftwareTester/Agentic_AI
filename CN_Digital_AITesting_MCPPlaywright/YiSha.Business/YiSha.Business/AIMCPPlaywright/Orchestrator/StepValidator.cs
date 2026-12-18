using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P4 (Post-Standardization Step Validation): Validates each standardized step
    /// against the site's page registry (PageCrawlingInformationEntity) and EAD
    /// (ElementAliasDictionaryEntity) before script generation.
    ///
    /// Invalid steps (e.g., navigate to a page name that doesn't exist in the site
    /// registry) are marked for deferral and SKIPPED — the case continues with the
    /// remaining valid steps. This prevents Step 2 from timing out because the
    /// page name from standardization doesn't match the real UI.
    ///
    /// Evidence: standardization accepts "Navigate to McpTestSuite page" but the
    /// actual page is "Test Case Library" — no validation against real UI caused
    /// downstream steps to timeout.
    /// </summary>
    public class StepValidator
    {
        private readonly PageCrawlingInformationBLL _pageBll;
        private readonly ElementAliasDictionaryBLL _eadBll;

        public StepValidator()
            : this(new PageCrawlingInformationBLL(), new ElementAliasDictionaryBLL())
        {
        }

        /// <summary>
        /// Constructor with BLL injection (for testing/extension).
        /// </summary>
        public StepValidator(
            PageCrawlingInformationBLL pageBll,
            ElementAliasDictionaryBLL eadBll)
        {
            _pageBll = pageBll ?? new PageCrawlingInformationBLL();
            _eadBll = eadBll ?? new ElementAliasDictionaryBLL();
        }

        /// <summary>
        /// Validate a list of standardized steps. Returns a list of validation
        /// results, one per step. Invalid steps should be skipped (not abort
        /// the entire case).
        /// </summary>
        /// <param name="steps">Standardized steps parsed from TestStepComplete JSON</param>
        /// <param name="projectId">Project ID used to scope page registry and EAD lookups</param>
        internal async Task<List<StepValidationResult>> ValidateStepsAsync(
            List<TestStep> steps, long projectId)
        {
            var results = new List<StepValidationResult>();
            if (steps == null || steps.Count == 0) return results;

            // Cache page names for this project to avoid repeated DB queries
            var pageNames = await LoadPageNamesAsync(projectId);
            // Cache EAD aliases for this project (soft validation only)
            var eadAliases = await LoadEadAliasesAsync(projectId);

            foreach (var step in steps)
            {
                var result = ValidateSingleStep(step, pageNames, eadAliases);
                results.Add(result);
            }
            return results;
        }

        /// <summary>
        /// Load known page names from the site's page registry for the given project.
        /// Protected virtual to allow test overrides (avoids DB dependency in tests).
        /// </summary>
        protected virtual async Task<List<string>> LoadPageNamesAsync(long projectId)
        {
            if (projectId <= 0) return new List<string>();
            try
            {
                var param = new PageCrawlingInformationListParam { ProjectId = projectId };
                var result = await _pageBll.GetList(param);
                return result?.Data
                    ?.Select(p => p.PageName)
                    .Where(n => !string.IsNullOrEmpty(n))
                    .ToList() ?? new List<string>();
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[StepValidator] LoadPageNamesAsync failed (non-fatal): projectId={projectId}, {ex.Message}");
                return new List<string>();
            }
        }

        /// <summary>
        /// Load EAD aliases for the given project. Used for soft validation only
        /// (warnings, not hard failures). Protected virtual for test overrides.
        /// </summary>
        protected virtual async Task<HashSet<string>> LoadEadAliasesAsync(long projectId)
        {
            if (projectId <= 0) return new HashSet<string>();
            try
            {
                var param = new ElementAliasDictionaryListParam
                {
                    ProjectId = projectId.ToString()
                };
                var result = await _eadBll.GetList(param);
                var aliases = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                if (result?.Data != null)
                {
                    foreach (var entry in result.Data)
                    {
                        if (!string.IsNullOrEmpty(entry.Alias))
                            aliases.Add(entry.Alias.Trim());
                        if (!string.IsNullOrEmpty(entry.ActualLabel))
                            aliases.Add(entry.ActualLabel.Trim());
                    }
                }
                return aliases;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[StepValidator] LoadEadAliasesAsync failed (non-fatal): projectId={projectId}, {ex.Message}");
                return new HashSet<string>();
            }
        }

        /// <summary>
        /// Validate a single step against the page registry and EAD.
        ///
        /// Navigate steps: HARD validation — if the page name doesn't exist in the
        /// site's page registry, the step is marked invalid (will be skipped).
        ///
        /// Click/fill/verify steps: SOFT validation — if the EAD has entries for
        /// this project but the step's label doesn't match any alias, a warning is
        /// logged but the step is NOT marked invalid (EAD may be incomplete).
        /// </summary>
        private StepValidationResult ValidateSingleStep(
            TestStep step, List<string> pageNames, HashSet<string> eadAliases)
        {
            var result = new StepValidationResult
            {
                StepNo = step.StepNo,
                IsValid = true,
                Suggestion = ""
            };

            var action = step.Action ?? "";
            var hint = step.ParsedIntentHint;

            // Determine if this is a navigate step
            bool isNavigate = IsNavigateStep(action, hint);

            if (isNavigate)
            {
                var pageName = ExtractPageName(action);
                if (!string.IsNullOrEmpty(pageName) && pageNames.Count > 0)
                {
                    if (!FuzzyMatchPageName(pageName, pageNames))
                    {
                        result.IsValid = false;
                        var preview = string.Join(", ", pageNames.Take(5));
                        result.Suggestion =
                            $"Page '{pageName}' not found in site page registry. " +
                            $"Known pages (first 5): {preview}. " +
                            "Re-record this step with the correct page name.";
                    }
                }
            }
            else if (eadAliases.Count > 0 && hint != null && !string.IsNullOrEmpty(hint.Label))
            {
                // Soft EAD validation: warn if label doesn't match any alias.
                // This is NOT a hard failure — EAD may be incomplete on first runs.
                if (!eadAliases.Contains(hint.Label.Trim()))
                {
                    // Only log a warning; do NOT mark as invalid.
                    // EAD is an alias mapping table, not a complete element registry.
                    LogHelper.Info(
                        $"[StepValidator] Step {step.StepNo}: label '{hint.Label}' " +
                        $"not found in EAD (soft check, non-blocking). EAD has {eadAliases.Count} entries.");
                }
            }

            return result;
        }

        /// <summary>
        /// Determine if a step is a navigate step based on intent_hint.action
        /// or action text containing "navigate to".
        /// </summary>
        internal static bool IsNavigateStep(string action, IntentHint hint)
        {
            if (hint?.Action != null &&
                hint.Action.Equals("navigate", StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
            if (!string.IsNullOrEmpty(action))
            {
                var lower = action.ToLowerInvariant();
                return lower.Contains("navigate to") || lower.Contains("go to ");
            }
            return false;
        }

        /// <summary>
        /// Extract the page name from a navigate action text.
        /// Examples:
        ///   "Navigate to McpTestSuite page" → "McpTestSuite"
        ///   "Navigate to Test Case Library" → "Test Case Library"
        ///   "Go to the Dashboard page" → "Dashboard"
        /// </summary>
        internal static string ExtractPageName(string action)
        {
            if (string.IsNullOrEmpty(action)) return null;

            // Pattern: "navigate to X page" or "navigate to X"
            var match = Regex.Match(
                action,
                @"navigate\s+to\s+(.+?)(?:\s+page)?(?:\s*$|\.|\s*;)",
                RegexOptions.IgnoreCase);
            if (match.Success)
            {
                return CleanPageName(match.Groups[1].Value);
            }

            // Pattern: "go to [the] X page" or "go to [the] X"
            match = Regex.Match(
                action,
                @"go\s+to\s+(?:the\s+)?(.+?)(?:\s+page)?(?:\s*$|\.|\s*;)",
                RegexOptions.IgnoreCase);
            if (match.Success)
            {
                return CleanPageName(match.Groups[1].Value);
            }

            return null;
        }

        private static string CleanPageName(string raw)
        {
            if (string.IsNullOrEmpty(raw)) return null;
            // Strip surrounding quotes, trim trailing punctuation/whitespace
            var cleaned = raw.Trim().Trim('"', '\'', '`');
            // Remove trailing "page" if present (already handled by regex but defensive)
            cleaned = Regex.Replace(cleaned, @"\s+page$", "", RegexOptions.IgnoreCase);
            return string.IsNullOrEmpty(cleaned) ? null : cleaned.Trim();
        }

        /// <summary>
        /// Fuzzy match the input page name against known page names.
        /// Case-insensitive, trims whitespace, and checks bidirectional Contains
        /// to handle partial matches (e.g., "Test Library" matches "Test Case Library").
        /// </summary>
        internal static bool FuzzyMatchPageName(string input, List<string> knownNames)
        {
            if (string.IsNullOrEmpty(input) || knownNames == null || knownNames.Count == 0)
                return false;

            var inputLower = input.ToLowerInvariant().Trim();

            // Exact match (case-insensitive)
            foreach (var known in knownNames)
            {
                if (string.IsNullOrEmpty(known)) continue;
                if (inputLower == known.ToLowerInvariant().Trim())
                    return true;
            }

            // Bidirectional Contains (handles partial page names)
            foreach (var known in knownNames)
            {
                if (string.IsNullOrEmpty(known)) continue;
                var knownLower = known.ToLowerInvariant().Trim();
                if (inputLower.Contains(knownLower) || knownLower.Contains(inputLower))
                    return true;
            }

            return false;
        }

        /// <summary>
        /// Remove invalid steps from the TestStepComplete JSON by step_no.
        /// Returns the updated JSON string. On any parse error, returns the original JSON.
        /// </summary>
        public static string RemoveInvalidStepsFromJson(string json, HashSet<int> invalidStepNos)
        {
            if (string.IsNullOrEmpty(json) || invalidStepNos == null || invalidStepNos.Count == 0)
                return json;

            try
            {
                var obj = JObject.Parse(json);
                var steps = obj["steps"] as JArray;
                if (steps == null) return json;

                var filtered = new JArray(
                    steps.Where(s =>
                    {
                        var stepNo = s["step_no"]?.Value<int>() ?? -1;
                        return !invalidStepNos.Contains(stepNo);
                    }));
                obj["steps"] = filtered;
                return obj.ToString(Newtonsoft.Json.Formatting.None);
            }
            catch
            {
                return json;
            }
        }

        // ============================================================
        // Spec: consistency-e2e-closure v1.3 Phase 6.3
        // constraint_registry.json consumption
        // ============================================================
        //
        // JSON schema path: <CMP_REPO>/output/{project}/constraint_registry.json
        //   - List of OperationConstraint objects, each with:
        //     - operation_id (md5 hash of element_id|action, 12 chars)
        //     - preconditions: {requires_suite, requires_case, requires_project}
        //     - postconditions: [{kind, rule, value, message, description}]
        //       kind ∈ {validation, state_change, error_message}
        //     - state_deps: [{state_var, state_type, effect}]
        //
        // Cross-reference: <CMP_REPO>/output/{project}/operation_registry.json
        //   - List of Operation objects with operation_id + element_id + action
        //     + element_type. Used to map (action, element_type) → operation_id.
        //
        // Consumption timing: After UnifiedExecutionVariableReplacer completes
        // and before StepExecutor runs. A failed validation produces
        // L1Verify root_cause=constraint_violation and aborts the case
        // (case-level Failed, not step-level retry) — this catches producer
        // bugs (harness generating steps that violate the harness contract)
        // before runtime wastes cycles on doomed execution.
        //
        // Skip conditions (non-blocking, warn only):
        //   1. constraint_registry.json or operation_registry.json does not exist
        //      for this project (harness Stage 2C/2B hasn't been run yet)
        //   2. No matching operation for (action, target_type) — the combo is
        //      not in the harness operation matrix (e.g., new element type)
        //   3. Matching constraint has no postconditions (no expectations to check)

        /// <summary>
        /// Cache of (project) → ConstraintIndex. Avoids re-reading JSON on
        /// every step within the same case. Cache is per-process; harness
        /// regeneration requires backend restart (acceptable for v1.3).
        /// </summary>
        private static readonly Dictionary<string, ConstraintIndex> _constraintCache
            = new Dictionary<string, ConstraintIndex>(StringComparer.OrdinalIgnoreCase);
        private static readonly object _constraintCacheLock = new object();

        /// <summary>
        /// Spec: consistency-e2e-closure v1.3 Phase 6.3 — Validate a step
        /// against harness-defined constraints (constraint_registry.json).
        ///
        /// NOTE: spec said "TestStepComplete step" but in C# runtime the
        /// parsed form is TestStep (the JSON string lives in
        /// TestCaseEntity.TestStepComplete). We accept TestStep for symmetry
        /// with ValidateStepsAsync which also takes TestStep. The TestStepComplete
        /// JSON string is the wire format; TestStep is the POCO.
        /// </summary>
        internal ValidationResult ValidateAgainstConstraint(TestStep step, string project)
        {
            if (step == null)
            {
                return ValidationResult.Skip("step is null");
            }

            var hint = step.ParsedIntentHint;
            if (hint == null || string.IsNullOrEmpty(hint.Action))
            {
                return ValidationResult.Skip("step has no parsed IntentHint or action");
            }

            // Resolve project slug (e.g., "testing_coworker")
            var slug = string.IsNullOrEmpty(project) ? "unknown" : project.Trim();
            if (slug == "unknown")
            {
                return ValidationResult.Skip("project slug is unknown");
            }

            // Load (cached) constraint index for this project
            ConstraintIndex index;
            lock (_constraintCacheLock)
            {
                if (!_constraintCache.TryGetValue(slug, out index))
                {
                    index = LoadConstraintIndex(slug);
                    _constraintCache[slug] = index;
                }
            }

            if (!index.IsLoaded)
            {
                // File missing → non-blocking skip with warn (spec 6.3 case c)
                LogHelper.Warn(
                    $"[StepValidator] constraint_registry not loaded for project={slug} " +
                    $"(reason: {index.LoadError}); skipping constraint validation " +
                    $"for step {step.StepNo} (non-blocking).");
                return ValidationResult.Skip(
                    $"constraint_registry not available for project={slug}");
            }

            // Find matching constraint by (action, target_type)
            var action = (hint.Action ?? "").ToLowerInvariant();
            var targetType = (hint.TargetType ?? "").ToLowerInvariant();
            if (string.IsNullOrEmpty(action))
            {
                return ValidationResult.Skip("step action is empty");
            }

            // ============================================================
            // Spec: intent-hint-dna-reference-mandate Phase 4
            // target.type whitelist check
            // ============================================================
            // Reject unsupported target.type (e.g. "table_column") with Fail
            // BEFORE looking up the (action, target_type) entry. Closes the
            // batch run #4 "Unsupported target type for click: table_column"
            // failure class — producer (harness) emits a target.type the
            // executor cannot route, so we fail fast at validation time
            // rather than letting the executor time out.
            //
            // Skip for navigate steps: navigate+menu is a valid combination.
            // IntentHintParser P-Fix-MenuAliasNormalize intentionally
            // preserves target_type="menu" for action="navigate" (it only
            // normalizes menu→menu_item for non-navigate actions), and
            // nl_tools_registry.py L1292 treats target_type="menu" as a
            // context="menu" signal for navigate routing. The whitelist
            // does not include "menu" (it is a ContextLiteral, not a
            // TargetType per IntentHint.TargetType docstring), so we must
            // skip the whitelist check for navigate to avoid false rejection.
            //
            // Empty whitelist (legacy bare-array constraint_registry.json
            // without target_type_whitelist field) → skip check (backward compat).
            if (!string.Equals(action, "navigate", StringComparison.OrdinalIgnoreCase)
                && index.TargetTypeWhitelist.Count > 0
                && !string.IsNullOrEmpty(targetType))
            {
                if (!index.TargetTypeWhitelist.Contains(targetType))
                {
                    var reason = $"unsupported_target_type: {targetType}";
                    LogHelper.Warn(
                        $"[StepValidator] constraint_violation on step {step.StepNo}: " +
                        $"{reason} (whitelist has {index.TargetTypeWhitelist.Count} entries: " +
                        $"{string.Join(",", index.TargetTypeWhitelist)})");
                    return ValidationResult.Fail(reason);
                }
            }

            var key = Tuple.Create(action, targetType);
            OperationConstraintEntry constraint;
            if (!index.ByActionTarget.TryGetValue(key, out constraint))
            {
                // Try action-only fallback (any target_type)
                var anyTarget = index.ByActionTarget.Keys
                    .FirstOrDefault(k => k.Item1 == action);
                if (anyTarget == null)
                {
                    // No matching operation → non-blocking skip (spec 6.3 case b)
                    LogHelper.Info(
                        $"[StepValidator] no constraint entry for action={action}, " +
                        $"target_type={targetType}; skipping validation for step {step.StepNo}.");
                    return ValidationResult.Skip(
                        $"no constraint entry for (action={action}, target_type={targetType})");
                }
                constraint = index.ByActionTarget[anyTarget];
            }

            // Validate postconditions
            if (constraint.Postconditions == null || constraint.Postconditions.Count == 0)
            {
                return ValidationResult.Pass(); // no expectations → trivially valid
            }

            var violations = new List<string>();
            foreach (var pc in constraint.Postconditions)
            {
                var kind = (pc["kind"]?.Value<string>() ?? "").ToLowerInvariant();
                if (kind == "state_change")
                {
                    // Step should signal a state change: either WaitNavigation=true
                    // (click triggers page navigation) OR Assertion.type=state_changed
                    bool hasStateChangeSignal = false;
                    if (hint.WaitNavigation == true) hasStateChangeSignal = true;
                    if (hint.Assertion != null)
                    {
                        var assertionType = (hint.Assertion["type"] ?? hint.Assertion["Type"])
                            ?.Value<string>();
                        if (!string.IsNullOrEmpty(assertionType) &&
                            assertionType.IndexOf("state", StringComparison.OrdinalIgnoreCase) >= 0)
                        {
                            hasStateChangeSignal = true;
                        }
                    }
                    if (!hasStateChangeSignal)
                    {
                        violations.Add(
                            $"postcondition kind=state_change expects WaitNavigation=true " +
                            $"or Assertion.type=state_changed, but step has " +
                            $"WaitNavigation={hint.WaitNavigation?.ToString() ?? "null"} " +
                            $"and Assertion={(hint.Assertion == null ? "null" : "present")}");
                    }
                }
                else if (kind == "error_message")
                {
                    // Step should be a verify-expecting-error: Expected=false
                    // (verifying error message IS shown = expected=false means
                    // element/state should NOT be present, OR Assertion.type=error)
                    bool expectedIsFalse = hint.Expected.HasValue && hint.Expected.Value == false;
                    if (!expectedIsFalse)
                    {
                        // Not all error_message postconditions require Expected=false;
                        // could be a fill that triggers error. Skip soft fail.
                        LogHelper.Info(
                            $"[StepValidator] postcondition kind=error_message for step " +
                            $"{step.StepNo} but hint.Expected={hint.Expected?.ToString() ?? "null"} " +
                            $"(non-fatal, may be action step).");
                    }
                }
                // kind="validation" — format/required/unique checks; can't be
                // validated statically (needs runtime DOM inspection)
            }

            if (violations.Count > 0)
            {
                var reason = string.Join(" | ", violations);
                LogHelper.Warn(
                    $"[StepValidator] constraint_violation on step {step.StepNo}: {reason}");
                return ValidationResult.Fail(reason);
            }

            return ValidationResult.Pass();
        }

        /// <summary>
        /// Load constraint_registry.json + operation_registry.json for a project
        /// and build a (action, target_type) → OperationConstraintEntry lookup.
        /// Returns empty index with LoadError set if files are missing or
        /// unparseable (non-fatal).
        /// </summary>
        private ConstraintIndex LoadConstraintIndex(string projectSlug)
        {
            var index = new ConstraintIndex();

            // Resolve CMP repo root. Mirrors OrchestratorResultService.cs
            // logic for HARNESS_SCRIPTS_DIR env var.
            string cmpRepoRoot = Environment.GetEnvironmentVariable("HARNESS_SCRIPTS_DIR");
            if (string.IsNullOrEmpty(cmpRepoRoot))
            {
                cmpRepoRoot = Path.GetFullPath(Path.Combine(
                    AppContext.BaseDirectory, "..", "..", "..", "..", "..", "..",
                    "CN_Digital_AITesting_MCPPlaywrightCMP"));
            }

            string outputDir = Path.Combine(cmpRepoRoot, "output", projectSlug);
            string constraintPath = Path.Combine(outputDir, "constraint_registry.json");
            string operationPath = Path.Combine(outputDir, "operation_registry.json");

            if (!File.Exists(constraintPath))
            {
                index.LoadError = $"constraint_registry.json not found at {constraintPath}";
                return index;
            }
            if (!File.Exists(operationPath))
            {
                index.LoadError = $"operation_registry.json not found at {operationPath}";
                return index;
            }

            try
            {
                // Load operation_registry: list of {operation_id, element_id, action, element_type}.
                // Format varies by pipeline: bare array OR object with "operations" field.
                // Try bare array first (most common), fall back to object wrapper.
                JArray opArray;
                string opText = File.ReadAllText(operationPath);
                try
                {
                    opArray = JArray.Parse(opText);
                }
                catch
                {
                    // Not a bare array — try object wrapper.
                    var opJson = JObject.Parse(opText);
                    opArray = opJson["operations"] as JArray;
                }
                if (opArray == null)
                {
                    index.LoadError = "operation_registry.json has no operations array";
                    return index;
                }

                // Build operation_id → (action, element_type) lookup
                var opById = new Dictionary<string, Tuple<string, string>>(
                    StringComparer.OrdinalIgnoreCase);
                foreach (var op in opArray)
                {
                    var opId = (op["operation_id"] ?? op["Operation_id"])?.Value<string>();
                    var action = (op["action"] ?? op["Action"])?.Value<string>();
                    var elemType = (op["element_type"] ?? op["Element_type"]
                                    ?? op["target_type"] ?? op["Target_type"])?.Value<string>();
                    if (!string.IsNullOrEmpty(opId) && !string.IsNullOrEmpty(action))
                    {
                        opById[opId] = Tuple.Create(
                            action.ToLowerInvariant(),
                            (elemType ?? "").ToLowerInvariant());
                    }
                }

                // Load constraint_registry: list of {operation_id, preconditions, postconditions, state_deps}
                //
                // Spec: intent-hint-dna-reference-mandate Phase 4 —
                // constraint_registry.json now emits object format
                // {"target_type_whitelist": [...], "constraints": [...]}.
                // Accept BOTH object format and legacy bare-array format
                // for backward compatibility (old files remain readable,
                // TargetTypeWhitelist stays empty → whitelist check skipped).
                string constraintText = File.ReadAllText(constraintPath);
                JArray constraintArray;
                JArray targetTypeWhitelistArray = null;
                try
                {
                    constraintArray = JArray.Parse(constraintText);
                }
                catch
                {
                    // Not a bare array — try object wrapper.
                    var constraintJson = JObject.Parse(constraintText);
                    constraintArray = constraintJson["constraints"] as JArray;
                    targetTypeWhitelistArray =
                        constraintJson["target_type_whitelist"] as JArray;
                }
                if (constraintArray == null)
                {
                    index.LoadError = "constraint_registry.json has no constraints array";
                    return index;
                }

                // Phase 4: populate TargetTypeWhitelist (empty for legacy
                // bare-array format → whitelist check skipped, backward compat)
                if (targetTypeWhitelistArray != null)
                {
                    foreach (var t in targetTypeWhitelistArray)
                    {
                        var tStr = t.Value<string>();
                        if (!string.IsNullOrEmpty(tStr))
                            index.TargetTypeWhitelist.Add(tStr.ToLowerInvariant());
                    }
                }

                foreach (var c in constraintArray)
                {
                    var opId = (c["operation_id"] ?? c["Operation_id"])?.Value<string>();
                    if (string.IsNullOrEmpty(opId)) continue;

                    Tuple<string, string> actionTarget;
                    if (!opById.TryGetValue(opId, out actionTarget)) continue;

                    var entry = new OperationConstraintEntry
                    {
                        OperationId = opId,
                        Action = actionTarget.Item1,
                        ElementType = actionTarget.Item2,
                        Preconditions = c["preconditions"] as JObject,
                        Postconditions = c["postconditions"] as JArray,
                        StateDeps = c["state_deps"] as JArray
                    };
                    index.ByActionTarget[actionTarget] = entry;
                }

                index.IsLoaded = true;
                LogHelper.Info(
                    $"[StepValidator] constraint index loaded for project={projectSlug}: " +
                    $"{index.ByActionTarget.Count} (action,target_type) entries");
            }
            catch (Exception ex)
            {
                index.LoadError = $"parse error: {ex.Message}";
                LogHelper.Warn(
                    $"[StepValidator] constraint index parse failed for project={projectSlug}: " +
                    $"{ex.Message}");
            }

            return index;
        }
    }

    /// <summary>
    /// Spec: consistency-e2e-closure v1.3 Phase 6.3
    /// In-memory lookup index for constraint_registry.json + operation_registry.json.
    /// Keyed by (action, target_type) tuple for O(1) step validation.
    /// </summary>
    internal class ConstraintIndex
{
    public bool IsLoaded { get; set; }
    public string LoadError { get; set; } = "";
    public Dictionary<Tuple<string, string>, OperationConstraintEntry> ByActionTarget
        = new Dictionary<Tuple<string, string>, OperationConstraintEntry>();

    /// <summary>
    /// Spec: intent-hint-dna-reference-mandate Phase 4
    /// Whitelist of target.type values the C# executor supports.
    /// Populated from constraint_registry.json "target_type_whitelist" field
    /// (object format). Empty for legacy bare-array format (no whitelist
    /// → whitelist check skipped, backward compatible).
    ///
    /// StepValidator.ValidateAgainstConstraint rejects any target.type not
    /// in this set with Fail("unsupported_target_type: {type}"), closing
    /// the batch run #4 "Unsupported target type for click: table_column"
    /// failure class.
    /// </summary>
    public HashSet<string> TargetTypeWhitelist { get; set; }
        = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
}

    /// <summary>
    /// Spec: consistency-e2e-closure v1.3 Phase 6.3
    /// One entry per operation_id from constraint_registry.json, joined with
    /// operation_registry.json for (action, target_type) lookup.
    /// </summary>
    internal class OperationConstraintEntry
    {
        public string OperationId { get; set; }
        public string Action { get; set; }
        public string ElementType { get; set; }
        public JObject Preconditions { get; set; }
        public JArray Postconditions { get; set; }
        public JArray StateDeps { get; set; }
    }

    /// <summary>
    /// Spec: consistency-e2e-closure v1.3 Phase 6.3
    /// Result of ValidateAgainstConstraint.
    /// Pass = step is valid per harness contract.
    /// Fail = step violates harness contract (case-level Failed, no retry).
    /// Skip = constraint registry missing or no matching entry (non-blocking).
    /// </summary>
    public class ValidationResult
    {
        public bool IsValid { get; private set; }
        public bool IsSkipped { get; private set; }
        public string Reason { get; private set; } = "";

        public static ValidationResult Pass() => new ValidationResult
        {
            IsValid = true,
            IsSkipped = false
        };

        public static ValidationResult Fail(string reason) => new ValidationResult
        {
            IsValid = false,
            IsSkipped = false,
            Reason = reason ?? ""
        };

        public static ValidationResult Skip(string reason) => new ValidationResult
        {
            IsValid = true,   // skipped = not failed (still allowed to execute)
            IsSkipped = true,
            Reason = reason ?? ""
        };
    }

    /// <summary>
    /// Result of validating a single standardized step.
    /// </summary>
    public class StepValidationResult
    {
        /// <summary>Step number from the standardized JSON (1-based).</summary>
        public int StepNo { get; set; }

        /// <summary>
        /// True if the step passed validation and should be executed.
        /// False if the step should be skipped (deferred).
        /// </summary>
        public bool IsValid { get; set; }

        /// <summary>
        /// Human-readable suggestion for fixing an invalid step
        /// (e.g., "Page 'X' not found. Re-record with correct page name.").
        /// Empty string for valid steps.
        /// </summary>
        public string Suggestion { get; set; }
    }
}
