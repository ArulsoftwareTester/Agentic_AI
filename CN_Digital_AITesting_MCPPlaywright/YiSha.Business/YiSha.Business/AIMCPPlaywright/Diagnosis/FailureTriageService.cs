using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Diagnosis
{
    /// <summary>
    /// Spec: harness-generic-hardening-and-diagnostic-skills (P2 — skill
    /// auto-trigger, execution stage).
    ///
    /// Skill batch-run-failure-triage as an AUTOMATIC hook:
    ///   - FailureAnalysisBLL.GetAiSuggestionAsync attaches TriageAsync for
    ///     EVERY failed case (unconditional — independent of the diagnostic
    ///     closed-loop flag), so the AI Analysis modal always carries the
    ///     decode-first triage.
    ///   - DiagnosticWorker invokes TriageAsync for every FailedDiagnosticPending
    ///     case when the closed loop flag is enabled.
    ///
    /// Hard rules (from the skill):
    ///   - NEVER propose raising a timeout without decoding the failed step's
    ///     action text + IntentHint first — timeout is usually a symptom
    ///     (element lookup used the wrong label), not the root cause.
    ///   - Every hypothesis must cite decoded evidence (step action text,
    ///     IntentHint label/locator).
    ///
    /// RunResult row formats (verified against DB 2026-09-03):
    ///   - TestSteps  : human step text, "2. fill 'Volume' input with value 'x'"
    ///   - ActualResult: base64 JSON {status, error, intent_hint{label, value,
    ///     action, context}, execution_source, failed_script, capability_gap}
    ///   - TestScript : base64 Python source (NOT a JSON steps array)
    ///
    /// The pure core (<see cref="Triage"/>) takes RunResult rows + raw
    /// IntentHints JSON so unit tests need no DB; <see cref="TriageAsync"/>
    /// is the thin DB-reading wrapper.
    /// </summary>
    public class FailureTriageService
    {
        private static readonly string[] FailureMarkers =
        {
            "not found", "no element", "no matching", "locator",
            "not visible", "not clickable", "timeout", "timed out",
            "failed", "failure", "error", "exception", "mismatch",
        };

        /// <summary>Executor fill format: "fill 'LABEL' input with value 'VALUE'".</summary>
        private static readonly Regex ExecutorFillRegex = new Regex(
            @"fill\s+'([^']*)'\s+input\s+with\s+value\s+'([^']*)'",
            RegexOptions.Compiled | RegexOptions.IgnoreCase);

        /// <summary>Legacy/harness fill format: "Fill 'VALUE' into the input field with label or placeholder 'LABEL'".</summary>
        private static readonly Regex HarnessFillRegex = new Regex(
            @"fill\s+'([^']*)'\s+into\s+the\s+input\s+field.*?'([^']*)'",
            RegexOptions.Compiled | RegexOptions.IgnoreCase);

        /// <summary>Max chars of failure evidence kept in the excerpt.</summary>
        private const int ExcerptLength = 300;

        private readonly TestCaseRunResultBLL _runResultBll = new();
        private readonly IntentHintBLL _intentHintBll = new();

        /// <summary>
        /// DB wrapper: load RunResult rows + IntentHints for the case, then
        /// run the pure triage core. Never throws — a triage failure yields
        /// DecodeOk=false so the diagnostic report still completes.
        /// </summary>
        public virtual async Task<FailureTriageReport> TriageAsync(long testCaseId, string runGuid)
        {
            try
            {
                if (testCaseId <= 0 || string.IsNullOrEmpty(runGuid))
                {
                    return new FailureTriageReport
                    {
                        TriagedAt = NowIso(),
                        RootCauseHypotheses = { "Triage skipped: testCaseId/runGuid missing." },
                    };
                }

                var rowsResult = await _runResultBll.GetList(
                    new TestCaseRunResultListParam { RunGuid = runGuid });
                var rows = rowsResult?.Data ?? new List<TestCaseRunResultEntity>();

                string intentHintsJson = null;
                try
                {
                    var hintResult = await _intentHintBll.GetTestCaseWithIntentHintsAsync(testCaseId);
                    intentHintsJson = hintResult?.Data?.IntentHints;
                }
                catch (Exception hintEx)
                {
                    LogHelper.Warn(
                        $"[FailureTriage] IntentHints load failed for caseId={testCaseId}: {hintEx.Message}");
                }

                return Triage(rows, intentHintsJson);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[FailureTriage] TriageAsync failed: {ex.Message}", ex);
                return new FailureTriageReport
                {
                    TriagedAt = NowIso(),
                    RootCauseHypotheses = { $"Triage failed: {ex.Message}" },
                };
            }
        }

        /// <summary>
        /// Pure decode-first triage core.
        ///   1. Decode each row's ActualResult (base64 JSON) → find the first
        ///      row with status=failed / an error message.
        ///   2. Parse the failed step number + action text from TestSteps
        ///      ("N. action text").
        ///   3. Evidence: intent_hint EMBEDDED in ActualResult (runtime truth
        ///      for the exact failing step) + DB IntentHints entry
        ///      (supplementary: recorded_locator; NOT used for label
        ///      cross-check — harness and execution step numbering can drift).
        ///   4. Classify + cross-check labels → ranked root-cause hypotheses.
        /// </summary>
        internal static FailureTriageReport Triage(
            IReadOnlyList<TestCaseRunResultEntity> runResults,
            string intentHintsJson)
        {
            var report = new FailureTriageReport { TriagedAt = NowIso() };

            var orderedRows = (runResults ?? new List<TestCaseRunResultEntity>())
                .Where(r => r != null)
                .OrderBy(r => r.Id ?? 0)
                .ToList();

            // ── Step 1: decode ActualResult per row, find the first failure ──
            TestCaseRunResultEntity failingRow = null;
            JObject failingActual = null;
            foreach (var row in orderedRows)
            {
                var decoded = DecodeActualResult(row.ActualResult);
                bool failed = decoded?["status"]?.Value<string>() == "failed"
                    || (decoded?["error"] != null && !decoded["error"].IsNilOrEmpty());
                if (failed)
                {
                    failingRow = row;
                    failingActual = decoded;
                    break;
                }
            }
            // Fallback: legacy rows carry plain-text failures in ActualResult.
            if (failingRow == null)
            {
                failingRow = orderedRows.FirstOrDefault(
                    r => ContainsFailureMarker(r.ActualResult));
            }

            if (failingRow == null)
            {
                report.RootCauseHypotheses.Add(
                    "No RunResult row with a failure message — failure detail lives outside " +
                    "per-step rows (check DebugInfo / orchestrator logs).");
                return report;
            }

            report.DecodeOk = failingActual != null
                || !string.IsNullOrEmpty(failingRow.ActualResult);

            string errorMessage = failingActual?["error"]?.Value<string>();
            report.FailureExcerpt = Excerpt(
                errorMessage ?? failingRow.ActualResult ?? string.Empty);

            // ── Step 2: failed step number + action text from TestSteps ──
            var (stepNo, actionText) = ParseStepText(failingRow.TestSteps);
            report.FailedStepNo = stepNo;
            report.ActionText = actionText;

            // ── Step 3: intent hint evidence ──
            // Runtime truth first: the hint embedded in the failing step's
            // own ActualResult. It belongs to the exact failing step, so the
            // label cross-check below is safe against step-numbering drift.
            var embeddedHint = failingActual?["intent_hint"] as JObject;
            string hintLabel = embeddedHint?["label"]?.Value<string>();
            string hintAction = embeddedHint?["action"]?.Value<string>();
            string hintContext = embeddedHint?["context"]?.Value<string>();
            string hintValue = embeddedHint?["value"]?.Value<string>();

            // Supplementary: DB IntentHints entry (recorded locator evidence).
            JToken dbHint = FindHintEntry(intentHintsJson, stepNo);
            string recordedLocator = ReadHintField(dbHint, "recorded_locator");
            string containerAnchor = ReadHintField(dbHint, "container_anchor");

            report.HintMissing = embeddedHint == null && dbHint == null && stepNo > 0;

            report.IntentHint = embeddedHint == null && dbHint == null
                ? null
                : new
                {
                    step_no = stepNo,
                    action = hintAction ?? dbHint?["Action"]?.Value<string>(),
                    label = hintLabel,
                    value = hintValue,
                    context = hintContext,
                    recorded_locator = recordedLocator,
                    container_anchor = containerAnchor,
                };

            // ── Step 4: label cross-check (the DealForce 9/3 incident class) ──
            // Executor format "fill 'LABEL' input with value 'VALUE'": the
            // extractor bug took the VALUE as the label — detect that the
            // runtime hint label is actually the fill VALUE.
            string expectedLabel = null, fillValue = null;
            if (!string.IsNullOrEmpty(actionText))
            {
                var execMatch = ExecutorFillRegex.Match(actionText);
                if (execMatch.Success)
                {
                    expectedLabel = execMatch.Groups[1].Value;
                    fillValue = execMatch.Groups[2].Value;
                }
                else
                {
                    var harnessMatch = HarnessFillRegex.Match(actionText);
                    if (harnessMatch.Success)
                    {
                        fillValue = harnessMatch.Groups[1].Value;
                        expectedLabel = harnessMatch.Groups[2].Value;
                    }
                }
            }

            bool labelMismatch = false;
            bool labelIsValue = false;
            if (!string.IsNullOrEmpty(hintLabel) && !string.IsNullOrEmpty(expectedLabel))
            {
                labelMismatch = !string.Equals(
                    hintLabel, expectedLabel, StringComparison.OrdinalIgnoreCase);
                labelIsValue = !string.IsNullOrEmpty(fillValue) && string.Equals(
                    hintLabel, fillValue, StringComparison.OrdinalIgnoreCase);
            }

            report.LabelMismatch = labelMismatch;
            report.Category = Classify(
                errorMessage ?? failingRow.ActualResult ?? string.Empty, labelMismatch);

            BuildHypotheses(report, expectedLabel, hintLabel, fillValue,
                labelIsValue, recordedLocator, hintContext, embeddedHint);
            return report;
        }

        /// <summary>
        /// Decode a row's ActualResult: base64 JSON → JObject; plain JSON →
        /// JObject; anything else → null (legacy plain-text failure rows are
        /// handled by the marker fallback in the caller).
        /// </summary>
        private static JObject DecodeActualResult(string actualResult)
        {
            if (string.IsNullOrEmpty(actualResult)) return null;
            try
            {
                string json;
                try
                {
                    json = Encoding.UTF8.GetString(Convert.FromBase64String(actualResult));
                }
                catch (FormatException)
                {
                    json = actualResult; // already plain text — maybe JSON
                }
                return JObject.Parse(json);
            }
            catch (Exception)
            {
                return null;
            }
        }

        /// <summary>
        /// Parse TestSteps ("2. fill 'Volume' input with value 'x'") into
        /// (step number, action text). Bare numbers or "start:"/"end" rows
        /// yield step 0.
        /// </summary>
        private static (int stepNo, string actionText) ParseStepText(string testSteps)
        {
            if (string.IsNullOrWhiteSpace(testSteps)) return (0, string.Empty);
            var match = Regex.Match(testSteps, @"^\s*(\d+)[.)]\s*(.*)$", RegexOptions.Singleline);
            if (match.Success)
            {
                int n = int.TryParse(match.Groups[1].Value, out var parsed) ? parsed : 0;
                return (n, match.Groups[2].Value.Trim());
            }
            return (0, testSteps.Trim());
        }

        private static bool ContainsFailureMarker(string actualResult)
        {
            if (string.IsNullOrEmpty(actualResult)) return false;
            var text = actualResult.ToLowerInvariant();
            return FailureMarkers.Any(m => text.Contains(m));
        }

        /// <summary>Find the IntentHint JSON entry for the failed step.</summary>
        private static JToken FindHintEntry(string intentHintsJson, int stepNo)
        {
            if (string.IsNullOrEmpty(intentHintsJson) || stepNo <= 0) return null;
            try
            {
                var arr = JArray.Parse(intentHintsJson);
                return arr.FirstOrDefault(e => (int?)e["StepNo"] == stepNo);
            }
            catch (Exception)
            {
                return null;
            }
        }

        /// <summary>Read a flat or PascalCase field off an IntentHint entry Target.</summary>
        private static string ReadHintField(JToken hintEntry, string field)
        {
            if (hintEntry == null) return null;
            var target = hintEntry["Target"];
            if (target == null) return null;
            return (target[field] ?? target[CharToUpper(field)])?.Value<string>();
        }

        private static string CharToUpper(string s)
        {
            return string.IsNullOrEmpty(s)
                ? s
                : char.ToUpperInvariant(s[0]) + s.Substring(1);
        }

        private static string Classify(string failureText, bool labelMismatch)
        {
            var text = (failureText ?? string.Empty).ToLowerInvariant();
            if (labelMismatch
                && (text.Contains("not found") || text.Contains("timeout")
                    || text.Contains("timed out") || text.Contains("not visible")))
            {
                return "label_mismatch";
            }
            if (text.Contains("timeout") || text.Contains("timed out"))
            {
                return "timeout";
            }
            if (text.Contains("not found") || text.Contains("no element")
                || text.Contains("no matching") || text.Contains("locator")
                || text.Contains("not visible") || text.Contains("not clickable"))
            {
                return "element_not_found";
            }
            if (text.Contains("navigate") || text.Contains("url"))
            {
                return "navigation_failure";
            }
            if (text.Contains("assert") || text.Contains("verify fail")
                || text.Contains("expected"))
            {
                return "assert_failed";
            }
            return "uncategorized";
        }

        private static void BuildHypotheses(
            FailureTriageReport report,
            string expectedLabel,
            string hintLabel,
            string fillValue,
            bool labelIsValue,
            string recordedLocator,
            string hintContext,
            JObject embeddedHint)
        {
            // Ranked: most specific root cause first.
            if (report.LabelMismatch)
            {
                if (labelIsValue)
                {
                    // The DealForce 9/3 incident signature: the extractor
                    // took the fill VALUE as the element label.
                    report.RootCauseHypotheses.Add(
                        $"Label extraction bug: runtime looked up label '{hintLabel}', which is " +
                        $"the fill VALUE, not the field label '{expectedLabel}' — fix the " +
                        "IntentHint label extraction; do NOT raise the timeout.");
                }
                else
                {
                    report.RootCauseHypotheses.Add(
                        $"Label mismatch: action text targets '{expectedLabel}' but the runtime " +
                        $"IntentHint label is '{hintLabel}' — element lookup used the wrong " +
                        "label. Fix the hint label source instead of raising the timeout.");
                }
            }
            if (report.HintMissing)
            {
                report.RootCauseHypotheses.Add(
                    $"Step {report.FailedStepNo} carries no IntentHint (neither embedded nor DB) — " +
                    "harness standardize did not cover this step, so runtime had to guess the " +
                    "locator. Re-run harness standardize/resolver for this case.");
            }
            if (report.Category == "element_not_found"
                && !string.IsNullOrEmpty(hintContext)
                && hintContext.IndexOf("form", StringComparison.OrdinalIgnoreCase) >= 0)
            {
                report.RootCauseHypotheses.Add(
                    $"Field lookup in '{hintContext}' context failed — if the field lives in a " +
                    "modal/wizard, verify the case has a form-open click BEFORE the fill step " +
                    "(harness form-open injection covers this).");
            }
            if (report.Category == "timeout")
            {
                report.RootCauseHypotheses.Add(
                    "Timeout is usually a SYMPTOM (element lookup with a wrong label or a form " +
                    "that never opened), not the root cause — decode the failed step's IntentHint " +
                    "before considering raising the timeout.");
            }
            if (!string.IsNullOrEmpty(recordedLocator))
            {
                report.RootCauseHypotheses.Add(
                    "IntentHint carries a recorded_locator — FastPath should prioritize it " +
                    "over label-based lookup for this step.");
            }
            if (embeddedHint != null && embeddedHint["capability_gap"] != null)
            {
                report.RootCauseHypotheses.Add(
                    $"Runtime reported a capability gap: {embeddedHint["capability_gap"]} — " +
                    "check the builder for this action type.");
            }
            if (report.Category == "navigation_failure")
            {
                report.RootCauseHypotheses.Add(
                    "Navigation failure — check that the case's resolved_url is present and " +
                    "consumed by FastPath (harness resolver stage output).");
            }
            if (report.RootCauseHypotheses.Count == 0)
            {
                report.RootCauseHypotheses.Add(
                    $"Category '{report.Category}' — review the failure excerpt and the " +
                    "decoded step action above for the manual next step.");
            }
        }

        private static string Excerpt(string text)
        {
            if (string.IsNullOrEmpty(text)) return string.Empty;
            text = text.Trim();
            return text.Length <= ExcerptLength ? text : text.Substring(0, ExcerptLength) + "…";
        }

        private static string NowIso()
        {
            return DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ssZ");
        }
    }

    /// <summary>Small JSON extension used above.</summary>
    internal static class JTokenExtensions
    {
        public static bool IsNilOrEmpty(this JToken token)
        {
            if (token == null) return true;
            var s = token.Value<string>();
            return string.IsNullOrEmpty(s);
        }
    }
}
