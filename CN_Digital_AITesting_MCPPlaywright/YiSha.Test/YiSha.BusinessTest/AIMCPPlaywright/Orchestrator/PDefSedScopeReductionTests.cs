using System.Collections.Generic;
using FluentAssertions;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P-DefSed-ScopeReduction: unit tests for
    /// OrchestratorStepExecutor.BuildSedimentIntentHintJson.
    ///
    /// Spec: enforce-intent-driven-execution-no-llm-redundancy/spec.md
    ///   P-DefSed previously sedimented the LLM-routed hintJson verbatim, which
    ///   overwrote the Standardize stage's IntentHint business fields
    ///   (action/target_type/context/label/value) with LLM non-deterministic output
    ///   → IntentHint drifted across 13 cases into 4 different shapes.
    ///
    /// Fix: business fields are ALWAYS taken from the DB hint (Standardize output,
    /// authoritative). Only execution-related fields (dna_id/dna_suggested_id/
    /// dna_params) are supplemented from the LLM-routed JSON when missing.
    ///
    /// Coverage:
    ///   1. Business fields non-empty in DB hint → NOT overwritten by LLM values
    ///   2. Business fields missing in DB hint → supplemented from LLM + flagged incomplete
    ///   3. dna_id missing in DB hint → supplemented from LLM
    ///   4. dna_id present in DB hint → NOT overwritten by LLM
    ///   5. dna_params object supplemented when missing
    ///   6. Other harness-time fields (column/row/recorded_locator) preserved from DB hint
    ///   7. Null/empty inputs handled gracefully
    ///   8. businessFieldsIncomplete flag correctly set
    ///   9. Malformed JSON inputs handled gracefully
    /// </summary>
    [TestFixture]
    public class PDefSedScopeReductionTests
    {
        // ============================================================
        // 1. Business fields non-empty in DB hint → NOT overwritten by LLM
        // ============================================================

        [Test]
        public void BuildSedimentIntentHintJson_BusinessFieldsComplete_PreservesDbBusinessFields()
        {
            // Arrange — DB hint has all 5 business fields; LLM has DIFFERENT values
            string dbHintJson = "{\"action\":\"select\",\"target_type\":\"menu_item\"," +
                "\"context\":\"menu\",\"label\":\"project navigator\",\"value\":\"Testing Coworker\"}";
            string llmRoutedJson = "{\"action\":\"click\",\"target_type\":\"link\"," +
                "\"context\":\"page\",\"label\":\"DIFFERENT\",\"value\":\"DIFFERENT_VAL\"}";

            // Act
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

            // Assert — business fields come from DB hint, NOT LLM
            var sediment = JObject.Parse(sedimentJson);
            sediment["action"].Value<string>().Should().Be("select",
                "DB hint is authoritative for business fields — LLM must not overwrite");
            sediment["target_type"].Value<string>().Should().Be("menu_item");
            sediment["context"].Value<string>().Should().Be("menu");
            sediment["label"].Value<string>().Should().Be("project navigator");
            sediment["value"].Value<string>().Should().Be("Testing Coworker");

            // No supplementation needed — DB hint was complete
            supplemented.Should().BeEmpty("no fields needed supplementation from LLM");
            businessIncomplete.Should().BeFalse("all 5 business fields were present in DB hint");
        }

        // ============================================================
        // 2. Business fields missing in DB hint → supplemented from LLM + flagged
        // ============================================================

        [Test]
        public void BuildSedimentIntentHintJson_BusinessFieldsMissing_SupplementedFromLlm()
        {
            // Arrange — DB hint missing label and value; LLM has them
            string dbHintJson = "{\"action\":\"click\",\"target_type\":\"button\"," +
                "\"context\":\"page\"}";
            string llmRoutedJson = "{\"action\":\"click\",\"target_type\":\"button\"," +
                "\"context\":\"page\",\"label\":\"Submit\",\"value\":\"submitted\"}";

            // Act
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

            // Assert — missing business fields supplemented from LLM
            var sediment = JObject.Parse(sedimentJson);
            sediment["label"].Value<string>().Should().Be("Submit",
                "missing business field supplemented from LLM");
            sediment["value"].Value<string>().Should().Be("submitted");

            // Flagged for CapabilityGap reporting
            businessIncomplete.Should().BeTrue(
                "DB hint was missing label and value — Standardize stage gap");
            supplemented.Should().Contain(new[] { "label", "value" },
                "label and value were supplemented from LLM");
        }

        [Test]
        public void BuildSedimentIntentHintJson_BusinessFieldsMissing_LlmAlsoEmpty_StillFlagged()
        {
            // Arrange — DB hint missing label; LLM also has no label
            string dbHintJson = "{\"action\":\"click\",\"target_type\":\"button\"," +
                "\"context\":\"page\"}";
            string llmRoutedJson = "{\"action\":\"click\",\"target_type\":\"button\"," +
                "\"context\":\"page\"}";

            // Act
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

            // Assert — gap detected but no supplementation possible
            businessIncomplete.Should().BeTrue(
                "DB hint was missing label and value — gap exists even if LLM can't supplement");
            supplemented.Should().NotContain(s => s == "label" || s == "value",
                "LLM also didn't have these fields — nothing to supplement");
            supplemented.Should().BeEmpty("no LLM values available for any missing field");
        }

        // ============================================================
        // 3. dna_id missing in DB hint → supplemented from LLM
        // ============================================================

        [Test]
        public void BuildSedimentIntentHintJson_DnaIdMissing_SupplementedFromLlm()
        {
            // Arrange — DB hint has no dna_id; LLM suggests one
            string dbHintJson = "{\"action\":\"select\",\"target_type\":\"menu_item\"," +
                "\"context\":\"menu\",\"label\":\"project navigator\"," +
                "\"value\":\"Testing Coworker\"}";
            string llmRoutedJson = "{\"action\":\"select\",\"target_type\":\"menu_item\"," +
                "\"context\":\"menu\",\"label\":\"project navigator\"," +
                "\"value\":\"Testing Coworker\",\"dna_id\":\"project_selector\"}";

            // Act
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

            // Assert — dna_id supplemented from LLM
            var sediment = JObject.Parse(sedimentJson);
            sediment["dna_id"].Value<string>().Should().Be("project_selector",
                "dna_id supplemented from LLM when missing in DB hint");
            supplemented.Should().Contain("dna_id");
            businessIncomplete.Should().BeFalse("all business fields were present");
        }

        // ============================================================
        // 4. dna_id present in DB hint → NOT overwritten by LLM
        // ============================================================

        [Test]
        public void BuildSedimentIntentHintJson_DnaIdPresent_NotOverwrittenByLlm()
        {
            // Arrange — DB hint has dna_id; LLM has a DIFFERENT dna_id
            string dbHintJson = "{\"action\":\"select\",\"target_type\":\"menu_item\"," +
                "\"context\":\"menu\",\"label\":\"project navigator\"," +
                "\"value\":\"Testing Coworker\",\"dna_id\":\"db_dna_id\"}";
            string llmRoutedJson = "{\"action\":\"select\",\"target_type\":\"menu_item\"," +
                "\"context\":\"menu\",\"label\":\"project navigator\"," +
                "\"value\":\"Testing Coworker\",\"dna_id\":\"llm_different_dna_id\"}";

            // Act
            var (sedimentJson, supplemented, _) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

            // Assert — DB dna_id preserved, LLM dna_id ignored
            var sediment = JObject.Parse(sedimentJson);
            sediment["dna_id"].Value<string>().Should().Be("db_dna_id",
                "DB hint's dna_id is authoritative — LLM cannot overwrite");
            supplemented.Should().NotContain("dna_id",
                "no supplementation needed — DB hint already had dna_id");
        }

        // ============================================================
        // 5. dna_params object supplemented when missing
        // ============================================================

        [Test]
        public void BuildSedimentIntentHintJson_DnaParamsMissing_SupplementedFromLlm()
        {
            // Arrange — DB hint has no dna_params; LLM has dna_params object
            string dbHintJson = "{\"action\":\"select\",\"target_type\":\"menu_item\"," +
                "\"context\":\"menu\",\"label\":\"project navigator\"," +
                "\"value\":\"Testing Coworker\",\"dna_id\":\"project_selector\"}";
            string llmRoutedJson = "{\"action\":\"select\",\"target_type\":\"menu_item\"," +
                "\"context\":\"menu\",\"label\":\"project navigator\"," +
                "\"value\":\"Testing Coworker\",\"dna_id\":\"project_selector\"," +
                "\"dna_params\":{\"project_name\":\"Testing Coworker\"}}";

            // Act
            var (sedimentJson, supplemented, _) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

            // Assert — dna_params object supplemented from LLM
            var sediment = JObject.Parse(sedimentJson);
            var dnaParams = sediment["dna_params"] as JObject;
            dnaParams.Should().NotBeNull("dna_params supplemented from LLM");
            dnaParams["project_name"].Value<string>().Should().Be("Testing Coworker");
            supplemented.Should().Contain("dna_params");
        }

        [Test]
        public void BuildSedimentIntentHintJson_DnaParamsPresent_NotOverwrittenByLlm()
        {
            // Arrange — DB hint has dna_params; LLM has different dna_params
            string dbHintJson = "{\"action\":\"select\",\"target_type\":\"menu_item\"," +
                "\"context\":\"menu\",\"label\":\"project navigator\"," +
                "\"value\":\"Testing Coworker\",\"dna_id\":\"project_selector\"," +
                "\"dna_params\":{\"project_name\":\"DB_VALUE\"}}";
            string llmRoutedJson = "{\"dna_params\":{\"project_name\":\"LLM_VALUE\"}}";

            // Act
            var (sedimentJson, supplemented, _) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

            // Assert — DB dna_params preserved
            var sediment = JObject.Parse(sedimentJson);
            var dnaParams = sediment["dna_params"] as JObject;
            dnaParams["project_name"].Value<string>().Should().Be("DB_VALUE",
                "DB hint's dna_params is authoritative");
            supplemented.Should().NotContain("dna_params");
        }

        // ============================================================
        // 6. Other harness-time fields preserved from DB hint
        // ============================================================

        [Test]
        public void BuildSedimentIntentHintJson_HarnessFields_PreservedFromDbHint()
        {
            // Arrange — DB hint has harness-time fields (column/row/recorded_locator);
            // LLM doesn't have them
            string dbHintJson = "{\"action\":\"click\",\"target_type\":\"link\"," +
                "\"context\":\"table\",\"label\":\"Project Name\",\"value\":\"flow\"," +
                "\"column\":\"Project Name\",\"row\":\"first\"," +
                "\"recorded_locator\":{\"css_selector\":\".row-0 .link\"}}";
            string llmRoutedJson = "{\"action\":\"click\",\"target_type\":\"link\"," +
                "\"context\":\"table\",\"label\":\"Project Name\",\"value\":\"flow\"}";

            // Act
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

            // Assert — harness-time fields preserved verbatim from DB hint
            var sediment = JObject.Parse(sedimentJson);
            sediment["column"].Value<string>().Should().Be("Project Name",
                "harness-time field preserved from DB hint");
            sediment["row"].Value<string>().Should().Be("first");
            var recordedLocator = sediment["recorded_locator"] as JObject;
            recordedLocator.Should().NotBeNull("recorded_locator preserved from DB hint");
            recordedLocator["css_selector"].Value<string>().Should().Be(".row-0 .link");

            businessIncomplete.Should().BeFalse("all business fields present");
            supplemented.Should().BeEmpty("no supplementation needed");
        }

        // ============================================================
        // 7. Null/empty inputs handled gracefully
        // ============================================================

        [Test]
        public void BuildSedimentIntentHintJson_BothNull_ReturnsEmptyJsonAndIncomplete()
        {
            // Act — both inputs null
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(null, null);

            // Assert — graceful handling, no crash
            var sediment = JObject.Parse(sedimentJson);
            sediment.Count.Should().Be(0, "no fields to merge from null inputs");
            businessIncomplete.Should().BeTrue(
                "all 5 business fields missing → incomplete flag set");
            supplemented.Should().BeEmpty("no LLM values available to supplement");
        }

        [Test]
        public void BuildSedimentIntentHintJson_BothEmpty_ReturnsEmptyJsonAndIncomplete()
        {
            // Act — both inputs empty strings
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson("", "");

            // Assert — graceful handling
            var sediment = JObject.Parse(sedimentJson);
            sediment.Count.Should().Be(0);
            businessIncomplete.Should().BeTrue("all business fields missing");
            supplemented.Should().BeEmpty();
        }

        [Test]
        public void BuildSedimentIntentHintJson_DbHintNull_LlmHasValues_UsesLlmValues()
        {
            // Arrange — DB hint null; LLM has business fields
            string llmRoutedJson = "{\"action\":\"click\",\"target_type\":\"button\"," +
                "\"context\":\"page\",\"label\":\"Submit\",\"value\":\"submit\"}";

            // Act
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(null, llmRoutedJson);

            // Assert — LLM values used (since DB hint is null, all fields are "missing")
            var sediment = JObject.Parse(sedimentJson);
            sediment["action"].Value<string>().Should().Be("click");
            sediment["label"].Value<string>().Should().Be("Submit");
            businessIncomplete.Should().BeTrue(
                "DB hint was null → all business fields considered missing");
            supplemented.Should().Contain(new[] { "action", "target_type", "context", "label", "value" });
        }

        // ============================================================
        // 8. businessFieldsIncomplete flag correctness
        // ============================================================

        [Test]
        public void BuildSedimentIntentHintJson_AllBusinessFieldsPresent_IncompleteFalse()
        {
            // Arrange — all 5 business fields present
            string dbHintJson = "{\"action\":\"fill\",\"target_type\":\"input\"," +
                "\"context\":\"form\",\"label\":\"username\",\"value\":\"testuser\"}";

            // Act
            var (_, _, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, null);

            // Assert
            businessIncomplete.Should().BeFalse(
                "all 5 business fields present → not incomplete");
        }

        [Test]
        public void BuildSedimentIntentHintJson_OneBusinessFieldMissing_IncompleteTrue()
        {
            // Arrange — only "value" missing
            string dbHintJson = "{\"action\":\"fill\",\"target_type\":\"input\"," +
                "\"context\":\"form\",\"label\":\"username\"}";

            // Act
            var (_, _, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, null);

            // Assert
            businessIncomplete.Should().BeTrue(
                "value is missing → incomplete (Standardize stage gap)");
        }

        [Test]
        public void BuildSedimentIntentHintJson_EmptyStringBusinessField_TreatedAsMissing()
        {
            // Arrange — "value" is empty string (not null but empty)
            string dbHintJson = "{\"action\":\"fill\",\"target_type\":\"input\"," +
                "\"context\":\"form\",\"label\":\"username\",\"value\":\"\"}";

            // Act
            var (_, _, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, null);

            // Assert — empty string treated as missing
            businessIncomplete.Should().BeTrue(
                "empty string value should be treated as missing (Standardize gap)");
        }

        // ============================================================
        // 9. Malformed JSON inputs handled gracefully
        // ============================================================

        [Test]
        public void BuildSedimentIntentHintJson_MalformedDbJson_HandledGracefully()
        {
            // Arrange — DB hint is malformed JSON
            string malformedDbJson = "{this is not valid json}";
            string llmRoutedJson = "{\"action\":\"click\",\"target_type\":\"button\"," +
                "\"context\":\"page\"}";

            // Act — should not throw
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(malformedDbJson, llmRoutedJson);

            // Assert — falls back to empty DB hint, supplements from LLM
            var sediment = JObject.Parse(sedimentJson);
            sediment["action"].Value<string>().Should().Be("click",
                "LLM values used when DB hint is malformed");
            businessIncomplete.Should().BeTrue(
                "malformed DB hint → all business fields considered missing");
            supplemented.Should().Contain("action");
        }

        [Test]
        public void BuildSedimentIntentHintJson_MalformedLlmJson_HandledGracefully()
        {
            // Arrange — LLM is malformed JSON; DB hint is complete
            string dbHintJson = "{\"action\":\"click\",\"target_type\":\"button\"," +
                "\"context\":\"page\",\"label\":\"Submit\",\"value\":\"submit\"}";
            string malformedLlmJson = "{broken json}";

            // Act — should not throw
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, malformedLlmJson);

            // Assert — DB hint preserved, no supplementation from malformed LLM
            var sediment = JObject.Parse(sedimentJson);
            sediment["action"].Value<string>().Should().Be("click");
            sediment["label"].Value<string>().Should().Be("Submit");
            businessIncomplete.Should().BeFalse("DB hint had all business fields");
            supplemented.Should().BeEmpty("malformed LLM JSON → no supplementation");
        }

        // ============================================================
        // 10. Realistic end-to-end scenario (Spec Scenario 1)
        // ============================================================

        [Test]
        public void BuildSedimentIntentHintJson_RealisticScenario_StandardizeComplete_LlmIdentical()
        {
            // Arrange — realistic scenario from spec §0.3:
            // Standardize output (DB hint) and LLM-routed output are statistically
            // identical. P-DefSed should preserve DB hint and not overwrite.
            string dbHintJson = "{\"action\":\"select\",\"target_type\":\"menu_item\"," +
                "\"context\":\"menu\",\"label\":\"project navigator\"," +
                "\"value\":\"Testing Coworker\",\"dna_id\":\"project_selector\"," +
                "\"dna_params\":{\"project_name\":\"Testing Coworker\"}}";
            // LLM-routed output (identical to DB hint — the redundancy from spec §0.3)
            string llmRoutedJson = "{\"action\":\"select\",\"target_type\":\"menu_item\"," +
                "\"context\":\"menu\",\"label\":\"project navigator\"," +
                "\"value\":\"Testing Coworker\"}";

            // Act
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

            // Assert — DB hint preserved verbatim (LLM added nothing new)
            var sediment = JObject.Parse(sedimentJson);
            sediment["action"].Value<string>().Should().Be("select");
            sediment["target_type"].Value<string>().Should().Be("menu_item");
            sediment["context"].Value<string>().Should().Be("menu");
            sediment["label"].Value<string>().Should().Be("project navigator");
            sediment["value"].Value<string>().Should().Be("Testing Coworker");
            sediment["dna_id"].Value<string>().Should().Be("project_selector");
            var dnaParams = sediment["dna_params"] as JObject;
            dnaParams["project_name"].Value<string>().Should().Be("Testing Coworker");

            businessIncomplete.Should().BeFalse("Standardize produced complete IntentHint");
            supplemented.Should().BeEmpty("LLM had nothing new to supplement");
        }

        [Test]
        public void BuildSedimentIntentHintJson_RealisticScenario_LlmAddsDnaSuggestedId()
        {
            // Arrange — DB hint complete; LLM adds a dna_suggested_id (LLM Router
            // occasionally suggests a low-confidence DNA strategy)
            string dbHintJson = "{\"action\":\"click\",\"target_type\":\"button\"," +
                "\"context\":\"page\",\"label\":\"Submit\",\"value\":\"submit\"}";
            string llmRoutedJson = "{\"action\":\"click\",\"target_type\":\"button\"," +
                "\"context\":\"page\",\"label\":\"Submit\",\"value\":\"submit\"," +
                "\"dna_suggested_id\":\"draft_button_locator\"}";

            // Act
            var (sedimentJson, supplemented, businessIncomplete) =
                OrchestratorStepExecutor.BuildSedimentIntentHintJson(dbHintJson, llmRoutedJson);

            // Assert — dna_suggested_id supplemented; business fields preserved
            var sediment = JObject.Parse(sedimentJson);
            sediment["dna_suggested_id"].Value<string>().Should().Be("draft_button_locator",
                "dna_suggested_id supplemented from LLM when DB hint lacks it");
            sediment["action"].Value<string>().Should().Be("click",
                "business field preserved from DB hint");

            businessIncomplete.Should().BeFalse("all business fields present");
            supplemented.Should().Contain("dna_suggested_id");
            supplemented.Should().NotContain(s => s == "action" || s == "label",
                "business fields were complete — no supplementation");
        }
    }
}
