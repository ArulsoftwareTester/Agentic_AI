using System;
using System.IO;
using System.Reflection;
using FluentAssertions;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-ResolvedUrlPreservePostHarness (2026-09-02):
    /// RestoreResolvedFieldsInIntentHints must re-inject
    /// resolved_url / resolved_menu_path from the pre-harness IntentHints
    /// snapshot into the re-standardized entries that lost them.
    ///
    /// Context (2026-09-02 DealForce batch, 152/154 finished cases failed):
    ///   Runtime STALE detection triggered TriggerHarnessStandardizeAsync →
    ///   harness standardize regenerated IntentHints from step text only,
    ///   dropping resolver-injected resolved_url / resolved_menu_path →
    ///   next run's menu-navigation step fell back to label-driven
    ///   _navigate_menu → "Navigation target 'Quote Analyzer' not found".
    ///
    /// Test coverage:
    ///   - Navigate step missing resolved fields + old entry has them → restored
    ///   - New entry already carries resolved_url → NOT overwritten (current
    ///     resolver output is authoritative, mirrors P-Fix-FastPathResolvedUrl)
    ///   - Semantic mismatch (different value) → no injection
    ///   - Step renumbering (project-switch prepend) → still restored
    ///     (alignment is action+value, not StepNo)
    ///   - Old hints have no resolved fields → returns null
    ///   - New hints have nothing missing → returns null
    ///   - Only url present in old → url restored, menu_path untouched
    /// </summary>
    [TestFixture]
    public class ResolvedUrlPreservePostHarnessTests
    {
        private static MethodInfo GetRestoreMethod()
        {
            var method = typeof(OrchestratorEngine).GetMethod(
                "RestoreResolvedFieldsInIntentHints",
                BindingFlags.NonPublic | BindingFlags.Static);
            method.Should().NotBeNull(
                "RestoreResolvedFieldsInIntentHints must exist as private static method");
            return method;
        }

        private static string InvokeRestore(string newHints, string oldHints, long caseId = 1)
        {
            return (string)GetRestoreMethod().Invoke(null, new object[] { newHints, oldHints, caseId });
        }

        /// <summary>Old hints: import-time snapshot with resolver output intact.</summary>
        private const string OldHintsWithResolved = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""header menu"",""value"":""Quote Analyzer"",""wait_navigation"":true,""llm_fallback_eligible"":false,""resolved_url"":""?view=quote"",""resolved_menu_path"":""Quote Analyzer""},""Source"":""harness_standardize""},
{""StepNo"":2,""Action"":""fill"",""Target"":{""context"":""form"",""action"":""fill"",""target_type"":""input"",""label"":""Client name"",""value"":""AutoTest-123""},""Source"":""harness_standardize""}
]";

        [Test]
        public void MissingResolvedFields_RestoredFromOld()
        {
            // Harness re-standardize regenerated entries without resolved fields.
            var newHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""header menu"",""value"":""Quote Analyzer"",""wait_navigation"":true,""llm_fallback_eligible"":false},""Source"":""harness_standardize""},
{""StepNo"":2,""Action"":""fill"",""Target"":{""context"":""form"",""action"":""fill"",""target_type"":""input"",""label"":""Client name"",""value"":""AutoTest-123""},""Source"":""harness_standardize""}
]";

            var result = InvokeRestore(newHints, OldHintsWithResolved);

            result.Should().NotBeNull("navigate entry lost its resolver fields");
            var arr = JArray.Parse(result);
            var step1 = (JObject)arr[0]["Target"];
            step1["resolved_url"]?.Value<string>().Should().Be("?view=quote");
            step1["resolved_menu_path"]?.Value<string>().Should().Be("Quote Analyzer");

            // Unrelated fill step must be untouched
            var step2 = (JObject)arr[1]["Target"];
            step2["resolved_url"].Should().BeNull();
            step2["resolved_menu_path"].Should().BeNull();
        }

        [Test]
        public void NewEntryAlreadyHasResolvedUrl_NotOverwritten()
        {
            // Current resolver output is authoritative — stale cached values
            // must never clobber it (same policy as P-Fix-FastPathResolvedUrl).
            // The entry carries a NEW url but is missing menu_path: the new
            // url must be kept, only the missing menu_path is filled in.
            var newHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""header menu"",""value"":""Quote Analyzer"",""resolved_url"":""?view=quote&v=2""},""Source"":""harness_standardize""}
]";

            var result = InvokeRestore(newHints, OldHintsWithResolved);

            result.Should().NotBeNull("menu_path is still missing and must be filled");
            var arr = JArray.Parse(result);
            var target = (JObject)arr[0]["Target"];
            target["resolved_url"]?.Value<string>().Should().Be("?view=quote&v=2",
                "current resolver url is authoritative — cached value must not overwrite it");
            target["resolved_menu_path"]?.Value<string>().Should().Be("Quote Analyzer",
                "missing menu_path is filled from the old snapshot");
        }

        [Test]
        public void NewEntryHasBothResolvedFields_ReturnsNull()
        {
            var newHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""header menu"",""value"":""Quote Analyzer"",""resolved_url"":""?view=quote&v=2"",""resolved_menu_path"":""Quote Analyzer v2""},""Source"":""harness_standardize""}
]";

            var result = InvokeRestore(newHints, OldHintsWithResolved);

            result.Should().BeNull("nothing missing — no restoration needed");
        }

        [Test]
        public void SemanticMismatch_NoInjection()
        {
            // Different menu value ('RFP Analyzer' vs 'Quote Analyzer') — the
            // old resolved_url belongs to another page, must not leak in.
            var newHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""header menu"",""value"":""RFP Analyzer"",""wait_navigation"":true},""Source"":""harness_standardize""}
]";

            var result = InvokeRestore(newHints, OldHintsWithResolved);

            result.Should().BeNull("value mismatch → no injection");
        }

        [Test]
        public void StepRenumbered_StillRestored()
        {
            // Project-switch Step 1 prepend shifts user steps by +1:
            // StepNo changes but action+value alignment still matches.
            var newHints = @"[
{""StepNo"":1,""Action"":""select"",""Target"":{""action"":""select"",""dna_id"":""project_selector"",""dna_params"":{""project_name"":""DealForce""}},""Source"":""harness_dna""},
{""StepNo"":2,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""header menu"",""value"":""Quote Analyzer"",""wait_navigation"":true},""Source"":""harness_standardize""}
]";

            var result = InvokeRestore(newHints, OldHintsWithResolved);

            result.Should().NotBeNull("alignment is action+value, immune to renumbering");
            var arr = JArray.Parse(result);
            var navTarget = (JObject)arr[1]["Target"];
            navTarget["resolved_url"]?.Value<string>().Should().Be("?view=quote");
            navTarget["resolved_menu_path"]?.Value<string>().Should().Be("Quote Analyzer");

            // dna step must not receive resolved fields
            var dnaTarget = (JObject)arr[0]["Target"];
            dnaTarget["resolved_url"].Should().BeNull();
        }

        [Test]
        public void OldHintsHaveNoResolvedFields_ReturnsNull()
        {
            var oldHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""label"":""header menu"",""value"":""Quote Analyzer""},""Source"":""harness_standardize""}
]";
            var newHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""label"":""header menu"",""value"":""Quote Analyzer""},""Source"":""harness_standardize""}
]";

            var result = InvokeRestore(newHints, oldHints);

            result.Should().BeNull("old snapshot has nothing to give");
        }

        [Test]
        public void OnlyUrlInOld_UrlRestored_MenuPathUntouched()
        {
            var oldHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""label"":""header menu"",""value"":""Quote Analyzer"",""resolved_url"":""?view=quote""},""Source"":""harness_standardize""}
]";
            var newHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""label"":""header menu"",""value"":""Quote Analyzer""},""Source"":""harness_standardize""}
]";

            var result = InvokeRestore(newHints, oldHints);

            result.Should().NotBeNull();
            var arr = JArray.Parse(result);
            var target = (JObject)arr[0]["Target"];
            target["resolved_url"]?.Value<string>().Should().Be("?view=quote");
            target["resolved_menu_path"].Should().BeNull("old had no menu_path");
        }

        [Test]
        public void ValueCaseInsensitive_StillRestored()
        {
            var newHints = @"[
{""StepNo"":1,""Action"":""Navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""label"":""header menu"",""value"":""quote analyzer""},""Source"":""harness_standardize""}
]";

            var result = InvokeRestore(newHints, OldHintsWithResolved);

            result.Should().NotBeNull("case-insensitive value match must restore");
            var arr = JArray.Parse(result);
            arr[0]["Target"]["resolved_url"]?.Value<string>().Should().Be("?view=quote");
        }

        [Test]
        public void EmptyOrNullInputs_ReturnNull()
        {
            InvokeRestore(null, OldHintsWithResolved).Should().BeNull();
            InvokeRestore(OldHintsWithResolved, null).Should().BeNull();
            InvokeRestore("", "").Should().BeNull();
        }

        [Test]
        public void MalformedJson_ReturnsNull_DoesNotThrow()
        {
            var result = InvokeRestore("not-json{", OldHintsWithResolved);
            result.Should().BeNull("parse failure must be swallowed (restore is best-effort)");
        }

        // ── P-Fix-StaleLoop (2026-09-02): source-contract regression guard ──
        // SetLlmFallbackEligibleAsync must NOT write BaseModifyTime. It runs
        // right after UpdateIntentHintsFieldsAsync in the harness write-back
        // chain; bumping BaseModifyTime there leaves the case PERPETUALLY
        // STALE (BaseModifyTime > IntentHintObtainedAt by ~tens of ms) and
        // every subsequent run re-triggers harness re-standardization
        // (Evidence: 2026-09-02 DealForce batch, 228/296 cases stuck).
        // The SQL is a local const — not reachable via mocks — so guard the
        // source directly.

        [Test]
        public void SetLlmFallbackEligibleSql_MustNotTouchBaseModifyTime()
        {
            var source = FindSourceFile("TestCaseService.cs",
                "YiSha.Business", "YiSha.Service", "AIMCPPlaywright");
            if (source == null)
            {
                Assert.Ignore("TestCaseService.cs not found relative to test bin — source-contract check skipped");
                return;
            }

            var text = File.ReadAllText(source);
            var methodStart = text.IndexOf("SetLlmFallbackEligibleAsync(long caseId, bool eligible)", StringComparison.Ordinal);
            methodStart.Should().BeGreaterThan(0, "method signature must exist in source");

            // Extract the method body (up to the end of the following method)
            var bodyEnd = text.IndexOf("public virtual async Task", methodStart + 10, StringComparison.Ordinal);
            bodyEnd.Should().BeGreaterThan(methodStart, "could not delimit method body");
            var body = text.Substring(methodStart, bodyEnd - methodStart);

            body.Should().NotContain("BaseModifyTime",
                "P-Fix-StaleLoop: SetLlmFallbackEligibleAsync must never write BaseModifyTime — " +
                "it runs in the harness write-back chain and makes every re-standardized case " +
                "perpetually STALE (BaseModifyTime > IntentHintObtainedAt)");
        }

        private static string FindSourceFile(string fileName, params string[] subPath)
        {
            // Walk up from the test bin directory to the repo root, then down
            // into the expected project subfolder.
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            for (var d = dir; d != null; d = d.Parent)
            {
                var candidate = Path.Combine(d.FullName,
                    Path.Combine(subPath));
                if (Directory.Exists(candidate))
                {
                    var file = Path.Combine(candidate, fileName);
                    if (File.Exists(file)) return file;
                }
                // Also check direct child (repo root level traversal)
                var direct = Path.Combine(d.FullName, fileName);
                if (File.Exists(direct) && d.Name == "AIMCPPlaywright") return direct;
            }
            return null;
        }
    }
}
