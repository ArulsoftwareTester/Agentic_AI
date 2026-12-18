using System;
using System.Collections.Generic;
using System.Reflection;
using FluentAssertions;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-DnaRestoreMisTarget (spec: harness-execution-contract-audit-and-p4-failures):
    /// RestoreDnaIdInIntentHints must NOT inject project_selector DNA into an
    /// unrelated menu-navigation step.
    ///
    /// Context (batch 2026-08-30, cases 8192/4480/3680/2288/1712):
    ///   The old logic restored dna_id into the FIRST IntentHints entry missing
    ///   dna_id. When harness standardize already regenerated Step1's DNA (via
    ///   ReinjectDnaFields), the first gap was Step2 ("navigate 'header menu'",
    ///   value='Capability Insights') — the project_selector DNA got injected
    ///   there. Execution re-ran project selection (ProjectSelector navigates to
    ///   /home?refresh=<ts>), Step3's fill then died with "Input not found" on
    ///   the wrong page (/home instead of /capability-insights).
    ///
    /// Fix:
    ///   Restore ONLY into a semantically aligned entry: Target.label equals the
    ///   old DNA entry's label, or matches /project\s*navigator/i. Mirrors
    ///   ReinjectDnaFields' action-text matching (immune to step reordering).
    ///
    /// Test coverage:
    ///   - Step2 "header menu" with Step1 already having dna_id → Step2 NOT injected
    ///   - Step1 "project navigator" missing dna_id → restored into Step1
    ///   - Step1 missing dna_id, Step2 "header menu" also missing → only Step1 restored
    ///   - No entry with aligned label → no restoration (returns null)
    /// </summary>
    [TestFixture]
    public class DnaRestoreMisTargetTests
    {
        private static MethodInfo GetRestoreMethod()
        {
            var method = typeof(OrchestratorEngine).GetMethod(
                "RestoreDnaIdInIntentHints",
                BindingFlags.NonPublic | BindingFlags.Static);
            method.Should().NotBeNull("RestoreDnaIdInIntentHints must exist as private static method");
            return method;
        }

        private static string InvokeRestore(string newHints, string oldHints, long caseId = 1)
        {
            return (string)GetRestoreMethod().Invoke(null, new object[] { newHints, oldHints, caseId });
        }

        private const string OldHintsWithDna = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""project navigator"",""value"":""Testing Coworker"",""dna_id"":""project_selector"",""dna_params"":{""project_name"":""Testing Coworker""},""fallback_ead_alias"":""project_navigator""},""Source"":""harness_dna""},
{""StepNo"":2,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""header menu"",""value"":""Capability Insights""},""Source"":""harness_standardize""}
]";

        [Test]
        public void Step1HasDna_Step2Missing_DnaNotInjectedIntoStep2()
        {
            // Scenario from the 2026-08-30 batch: harness standardize (plus
            // ReinjectDnaFields) regenerated Step1's dna_id, Step2 has none.
            var newHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""project navigator"",""dna_id"":""project_selector""},""Source"":""harness_dna""},
{""StepNo"":2,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""header menu"",""value"":""Capability Insights""},""Source"":""harness_standardize""}
]";
            var result = InvokeRestore(newHints, OldHintsWithDna);

            // Nothing to restore — Step1 already has dna, Step2 is NOT aligned
            result.Should().BeNull("Step2 'header menu' must not receive project_selector DNA");
        }

        [Test]
        public void Step1MissingDna_RestoredIntoStep1()
        {
            var newHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""project navigator"",""value"":""Testing Coworker""},""Source"":""harness_standardize""},
{""StepNo"":2,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""header menu"",""value"":""Capability Insights""},""Source"":""harness_standardize""}
]";
            var result = InvokeRestore(newHints, OldHintsWithDna);

            result.Should().NotBeNull();
            var arr = JArray.Parse(result);
            var step1 = (JObject)arr[0]["Target"];
            step1["dna_id"]?.Value<string>().Should().Be("project_selector");
            step1["dna_params"]?["project_name"]?.Value<string>().Should().Be("Testing Coworker");
            step1["fallback_ead_alias"]?.Value<string>().Should().Be("project_navigator");
            arr[0]["Source"]?.Value<string>().Should().Be("harness_dna_restored");

            // Step2 must remain untouched
            var step2 = (JObject)arr[1]["Target"];
            step2["dna_id"].Should().BeNull("Step2 must stay DNA-free");
        }

        [Test]
        public void LabelCaseInsensitive_StillRestored()
        {
            var newHints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""Project Navigator""},""Source"":""harness_standardize""}
]";
            var result = InvokeRestore(newHints, OldHintsWithDna);

            result.Should().NotBeNull("case-insensitive label match must restore");
            var arr = JArray.Parse(result);
            arr[0]["Target"]["dna_id"]?.Value<string>().Should().Be("project_selector");
        }

        [Test]
        public void NoAlignedEntry_ReturnsNull()
        {
            var newHints = @"[
{""StepNo"":1,""Action"":""fill"",""Target"":{""context"":""form"",""action"":""fill"",""target_type"":""input"",""label"":""Search action / selector / target""},""Source"":""harness_standardize""}
]";
            var result = InvokeRestore(newHints, OldHintsWithDna);

            result.Should().BeNull("no aligned entry → no restoration");
        }

        // ── P-Fix-DnaLoadSanitize: sanitize PERSISTED pollution at DB load time ──
        // Batch 2026-08-30 17:19: the pre-fix mis-restore wrote dna_id=
        // project_selector into Step2 (click 'Capability Insights') and it was
        // PERSISTED to TestCaseEntity.IntentHints. Every subsequent run reads
        // the polluted column directly — restore-time gates never fire because
        // dna_id is already present. SanitizeProjectSelectorDna must strip it.

        private static List<YiSha.Business.AIMCPPlaywright.Orchestrator.IntentHintEntry>
            ParseEntries(string json) =>
            Newtonsoft.Json.JsonConvert.DeserializeObject<
                List<YiSha.Business.AIMCPPlaywright.Orchestrator.IntentHintEntry>>(json);

        private const string PersistedPollutionHints = @"[
{""StepNo"":1,""Action"":""select"",""Target"":{""context"":""menu"",""action"":""select"",""target_type"":""menu_item"",""label"":""Testing Coworker"",""value"":""Testing Coworker"",""dna_id"":""project_selector"",""dna_params"":{""project_name"":""Testing Coworker""},""fallback_ead_alias"":""project_navigator""},""Source"":""harness_dna_restored""},
{""StepNo"":2,""Action"":""click"",""Target"":{""context"":""menu"",""action"":""click"",""target_type"":""menu_item"",""label"":""Capability Insights"",""value"":""Capability Insights"",""dna_id"":""project_selector"",""dna_params"":{""project_name"":""Testing Coworker""},""fallback_ead_alias"":""project_navigator""},""Source"":""harness_dna_restored""},
{""StepNo"":3,""Action"":""fill"",""Target"":{""context"":""form"",""action"":""fill"",""target_type"":""input"",""label"":""Search action / selector / target""},""Source"":""harness_standardize""}
]";

        [Test]
        public void Sanitize_PersistedStep2Pollution_StrippedStep1Kept()
        {
            var entries = ParseEntries(PersistedPollutionHints);

            int stripped = IntentHintLoader.SanitizeProjectSelectorDna(entries, 42);

            stripped.Should().Be(1, "only Step2 is misaligned");

            // Step1 (select, label == project_name) keeps its DNA
            var step1 = (JObject)entries[0].Target;
            step1["dna_id"]?.Value<string>().Should().Be("project_selector");
            step1["dna_params"].Should().NotBeNull();
            step1["fallback_ead_alias"].Should().NotBeNull();

            // Step2 (click 'Capability Insights') must be stripped clean
            var step2 = (JObject)entries[1].Target;
            step2["dna_id"].Should().BeNull("polluted Step2 DNA must be stripped");
            step2["dna_params"].Should().BeNull();
            step2["fallback_ead_alias"].Should().BeNull();
            step2["label"]?.Value<string>().Should().Be("Capability Insights",
                "non-DNA fields must survive the strip");

            // Step3 untouched (no dna_id to begin with)
            entries[2].Target["label"]?.Value<string>().Should().Be("Search action / selector / target");
        }

        [Test]
        public void Sanitize_CleanHints_NothingStripped()
        {
            var entries = ParseEntries(PersistedPollutionHints);
            // Remove the pollution to simulate a clean case
            ((JObject)entries[1].Target).Remove("dna_id");
            ((JObject)entries[1].Target).Remove("dna_params");
            ((JObject)entries[1].Target).Remove("fallback_ead_alias");

            int stripped = IntentHintLoader.SanitizeProjectSelectorDna(entries, 42);

            stripped.Should().Be(0);
            entries[0].Target["dna_id"]?.Value<string>().Should().Be("project_selector");
        }

        [Test]
        public void Sanitize_NavigatorLabelKept_EvenWithoutSelectAction()
        {
            // 'project navigator' label alone qualifies even when action is navigate
            var hints = @"[
{""StepNo"":1,""Action"":""navigate"",""Target"":{""context"":""menu"",""action"":""navigate"",""target_type"":""menu_item"",""label"":""project navigator"",""dna_id"":""project_selector""},""Source"":""harness_dna""}
]";
            var entries = ParseEntries(hints);

            int stripped = IntentHintLoader.SanitizeProjectSelectorDna(entries, 42);

            stripped.Should().Be(0);
            entries[0].Target["dna_id"]?.Value<string>().Should().Be("project_selector");
        }

        [Test]
        public void Sanitize_OtherDnaId_Untouched()
        {
            // Conservative: non-project_selector dna_id values are left alone
            var hints = @"[
{""StepNo"":2,""Action"":""click"",""Target"":{""label"":""Capability Insights"",""dna_id"":""some_other_dna""},""Source"":""harness_standardize""}
]";
            var entries = ParseEntries(hints);

            int stripped = IntentHintLoader.SanitizeProjectSelectorDna(entries, 42);

            stripped.Should().Be(0);
            entries[0].Target["dna_id"]?.Value<string>().Should().Be("some_other_dna");
        }

        // ── P-Fix-ClickTargetFieldScrub: strip expected/empty-value on
        // non-verify targets (batch 2026-08-30 18:01, case 1013725836840407040:
        // LLM workflow path misread expected:false as the button label →
        // "Button 'false' not found in form") ──

        [Test]
        public void Scrub_ClickTargetWithExpectedAndEmptyValue_Stripped()
        {
            var hints = @"[
{""StepNo"":3,""Action"":""click"",""Target"":{""context"":""form"",""action"":""click"",""target_type"":""button"",""label"":""Add Account"",""value"":"""",""expected"":false},""Source"":""harness_standardize""}
]";
            var entries = ParseEntries(hints);

            int scrubbed = IntentHintLoader.SanitizeNonVerifyTargetFields(entries, 42);

            scrubbed.Should().Be(1);
            var t = (JObject)entries[0].Target;
            t["expected"].Should().BeNull("expected is verify-only assertion state");
            t["value"].Should().BeNull("empty value is noise");
            t["label"]?.Value<string>().Should().Be("Add Account", "label survives");
        }

        [Test]
        public void Scrub_VerifyStepUntouched()
        {
            var hints = @"[
{""StepNo"":4,""Action"":""verify"",""Target"":{""context"":""form"",""action"":""verify"",""target_type"":""input"",""label"":""search box"",""value"":""Search action / selector / target"",""expected"":true},""Source"":""harness_standardize""}
]";
            var entries = ParseEntries(hints);

            int scrubbed = IntentHintLoader.SanitizeNonVerifyTargetFields(entries, 42);

            scrubbed.Should().Be(0, "verify steps keep expected/value semantics");
            entries[0].Target["expected"]?.Value<bool>().Should().BeTrue();
            entries[0].Target["value"]?.Value<string>().Should().Be("Search action / selector / target");
        }

        [Test]
        public void Scrub_FillMeaningfulValueKept()
        {
            var hints = @"[
{""StepNo"":3,""Action"":""fill"",""Target"":{""context"":""form"",""action"":""fill"",""target_type"":""input"",""label"":""name"",""value"":""boundary value: 10k chars""},""Source"":""harness_standardize""}
]";
            var entries = ParseEntries(hints);

            int scrubbed = IntentHintLoader.SanitizeNonVerifyTargetFields(entries, 42);

            scrubbed.Should().Be(0, "non-empty fill value is the test payload");
            entries[0].Target["value"]?.Value<string>().Should().Be("boundary value: 10k chars");
        }
    }
}
