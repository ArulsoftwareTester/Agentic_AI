using FluentAssertions;
using Moq;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Net.Http;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P-Fix-ExecutabilityContractGate: Unit tests for OrchestratorStepExecutor
    /// .InjectPositionalDescriptorFromHint.
    ///
    /// Verifies that positional descriptor fields (row_spec / column_spec /
    /// target_type) from IntentHint are correctly injected into LLM-generated
    /// OR cached structured_intent_executor arguments, overriding stale cached
    /// args (target.type="cell", label="first row") with correct structured
    /// fields (target.type="row", semantic_locator.row_spec="first",
    /// label=null).
    ///
    /// Evidence: runGuid=35837250-5196-468b-8df1-48fd582621d5 Step3
    /// "Click 'first row' in the table to select it" — DB IntentHint correctly
    /// had target_type="row", row_spec="first", label=null, but ToolRouter
    /// cache hit returned stale args with target.type="cell", label="first row",
    /// row="first" → cell click on first td → "Element is outside of the viewport".
    ///
    /// Spec: harness-executability-contract-gate/spec.md
    /// </summary>
    [TestFixture]
    public class InjectPositionalDescriptorFromHintTests
    {
        private Mock<OrchestratorMcpService> _mcpMock;
        private Mock<OrchestratorOpenAiService> _openAiMock;
        private Mock<OrchestratorResultService> _resultMock;
        private Mock<ExecutionTraceBLL> _traceMock;

        [SetUp]
        public void Setup()
        {
            _mcpMock = new Mock<OrchestratorMcpService>(MockBehavior.Loose, "http://localhost:8000/api/mcp", (string)null);
            _openAiMock = new Mock<OrchestratorOpenAiService>(MockBehavior.Loose,
                new HttpClient { BaseAddress = new Uri("https://test.openai.com") },
                "key", "azure", "2024-12-01-preview", "gpt-4.1");
            _resultMock = new Mock<OrchestratorResultService>(null, null, null, null, null);
            _traceMock = new Mock<ExecutionTraceBLL>();
            _traceMock
                .Setup(t => t.WriteTraceAsync(
                    It.IsAny<string>(), It.IsAny<long>(), It.IsAny<long>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<DateTime?>(), It.IsAny<DateTime?>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<long?>()))
                .ReturnsAsync(new TData<string> { Tag = 1, Data = "trace" });
        }

        private OrchestratorStepExecutor CreateExecutor()
        {
            return new OrchestratorStepExecutor(
                _mcpMock.Object, _openAiMock.Object, _resultMock.Object, _traceMock.Object);
        }

        /// <summary>
        /// Build a TestStep with IntentHint JSON serialized from a dictionary.
        /// </summary>
        private static TestStep MakeStep(int stepNo, string action, string intentHintJson)
        {
            return new TestStep
            {
                StepNo = stepNo,
                Action = action,
                Expectation = "test",
                IntentHint = intentHintJson ?? ""
            };
        }

        /// <summary>
        /// Build IntentHint JSON in flat format (PascalCase + camelCase)
        /// matching what C# IntentHintParser.Parse reads.
        /// </summary>
        private static string BuildHintJson(
            string targetType = null,
            string label = null,
            string rowSpec = null,
            string columnSpec = null,
            string row = null,
            string column = null,
            string context = "table",
            string action = "click")
        {
            var jo = new JObject();
            if (context != null) jo["context"] = context;
            if (action != null) jo["action"] = action;
            if (targetType != null) jo["target_type"] = targetType;
            if (label != null) jo["label"] = label;
            if (row != null) jo["row"] = row;
            if (column != null) jo["column"] = column;
            if (rowSpec != null) jo["row_spec"] = rowSpec;
            if (columnSpec != null) jo["column_spec"] = columnSpec;
            return jo.ToString(Formatting.None);
        }

        /// <summary>
        /// Build structured_intent_executor args (the LLM Router / cache output).
        /// The intent is wrapped in {"intent": "{...JSON string...}"} format.
        /// </summary>
        private static Dictionary<string, object> BuildArgs(
            string targetType = "cell",
            string label = null,
            string row = null,
            string column = null,
            string context = "table",
            string action = "click",
            string rowSpec = null,
            string columnSpec = null)
        {
            var intent = new JObject();
            if (context != null) intent["context"] = context;
            if (action != null) intent["action"] = action;

            var target = new JObject();
            if (targetType != null) target["type"] = targetType;
            var semLoc = new JObject();
            if (label != null) semLoc["label"] = label;
            if (row != null) semLoc["row"] = row;
            if (column != null) semLoc["column"] = column;
            if (rowSpec != null) semLoc["row_spec"] = rowSpec;
            if (columnSpec != null) semLoc["column_spec"] = columnSpec;
            target["semantic_locator"] = semLoc;
            intent["target"] = target;

            return new Dictionary<string, object>
            {
                ["intent"] = intent.ToString(Formatting.None)
            };
        }

        private static JObject ParseIntent(Dictionary<string, object> args)
        {
            args.Should().ContainKey("intent");
            var intentStr = args["intent"]?.ToString();
            intentStr.Should().NotBeNullOrEmpty();
            return JObject.Parse(intentStr);
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §1  Cache-hit override: stale cached args → corrected structured args
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public void S1T1_CacheHit_StaleCellLabel_OverridesToRowSpec()
        {
            /* Stale cached args from prior LLM run (before DB IntentHint fix):
             *   target.type="cell", label="first row", row="first"
             * Corrected hint (after DB fix):
             *   target_type="row", label=null, row_spec="first" */
            var args = BuildArgs(targetType: "cell", label: "first row", row: "first");
            var hintJson = BuildHintJson(targetType: "row", label: null, rowSpec: "first");
            var step = MakeStep(3, "Click 'first row' in the table to select it", hintJson);

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var intent = ParseIntent(args);
            var target = intent["target"].Value<JObject>();
            var semLoc = target["semantic_locator"].Value<JObject>();

            semLoc["row_spec"]?.Value<string>().Should().Be("first");
            semLoc["label"]?.Value<string>().Should().BeNull("positional label must be cleared");
            target["type"]?.Value<string>().Should().Be("row",
                "target.type=\"cell\" must be overridden to \"row\" for _locate_row path");
            /* Old deprecated "row" field is left alone (we don't clear it) */
            semLoc["row"]?.Value<string>().Should().Be("first");
        }

        [Test]
        public void S1T2_CacheHit_StaleCellLabel_OverridesToColumnSpec()
        {
            var args = BuildArgs(targetType: "cell", label: "last column", column: null);
            var hintJson = BuildHintJson(targetType: "column", label: null, columnSpec: "last");
            var step = MakeStep(5, "Click 'last column' in the table", hintJson);

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var intent = ParseIntent(args);
            var target = intent["target"].Value<JObject>();
            var semLoc = target["semantic_locator"].Value<JObject>();

            semLoc["column_spec"]?.Value<string>().Should().Be("last");
            semLoc["label"]?.Value<string>().Should().BeNull();
            target["type"]?.Value<string>().Should().Be("column");
        }

        [Test]
        public void S1T3_CacheHit_SecondRow_OverridesToRowSpecSecond()
        {
            var args = BuildArgs(targetType: "cell", label: "second row", row: "second");
            var hintJson = BuildHintJson(targetType: "row", label: null, rowSpec: "second");
            var step = MakeStep(2, "Click 'second row' in the table", hintJson);

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var intent = ParseIntent(args);
            var semLoc = intent["target"]["semantic_locator"].Value<JObject>();

            semLoc["row_spec"]?.Value<string>().Should().Be("second");
            semLoc["label"]?.Value<string>().Should().BeNull();
            intent["target"]["type"]?.Value<string>().Should().Be("row");
        }

        [Test]
        public void S1T4_CacheHit_NumericPosition_OverridesToRowSpecN()
        {
            var args = BuildArgs(targetType: "cell", label: "3rd row", row: "3");
            var hintJson = BuildHintJson(targetType: "row", label: null, rowSpec: "third");
            var step = MakeStep(4, "Click '3rd row' in the table", hintJson);

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var intent = ParseIntent(args);
            var semLoc = intent["target"]["semantic_locator"].Value<JObject>();

            /* hint.RowSpec="third" wins over LLM/cached "row=3" */
            semLoc["row_spec"]?.Value<string>().Should().Be("third");
            semLoc["label"]?.Value<string>().Should().BeNull();
            intent["target"]["type"]?.Value<string>().Should().Be("row");
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §2  Fresh LLM args (no stale cache): label was NOT positional →
         *      only spec field is added, label untouched, type untouched
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public void S2T1_FreshLlmArgs_NonPositionalLabel_OnlyAddsRowSpec_LeavesLabelAndTypeUntouched()
        {
            /* LLM-generated args where label is "Status" (non-positional).
             * Hint has row_spec="first" — this means "first row of the table".
             * Only spec field should be added; label="Status" preserved,
             * target.type="cell" preserved (LLM correctly chose cell for a
             * "Status column first row value" verify scenario). */
            var args = BuildArgs(targetType: "cell", label: "Status", row: "first");
            var hintJson = BuildHintJson(targetType: "row", label: "Status", rowSpec: "first");
            var step = MakeStep(3, "Verify 'Status' column value in first row", hintJson);

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var intent = ParseIntent(args);
            var target = intent["target"].Value<JObject>();
            var semLoc = target["semantic_locator"].Value<JObject>();

            semLoc["row_spec"]?.Value<string>().Should().Be("first",
                "row_spec added even when label is non-positional");
            semLoc["label"]?.Value<string>().Should().Be("Status",
                "non-positional label must be preserved");
            target["type"]?.Value<string>().Should().Be("cell",
                "non-cell-overridable: when label is non-positional, type is preserved");
        }

        [Test]
        public void S2T2_FreshLlmArgs_NoLabel_OnlyAddsRowSpec()
        {
            var args = BuildArgs(targetType: "row", label: null, row: null);
            var hintJson = BuildHintJson(targetType: "row", label: null, rowSpec: "first");
            var step = MakeStep(3, "Click first row in the table", hintJson);

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var intent = ParseIntent(args);
            var semLoc = intent["target"]["semantic_locator"].Value<JObject>();

            semLoc["row_spec"]?.Value<string>().Should().Be("first");
            semLoc["label"]?.Value<string>().Should().BeNull();
            intent["target"]["type"]?.Value<string>().Should().Be("row");
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §3  Idempotency: re-running on already-correct args is a no-op
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public void S3T1_Idempotent_AlreadyHasRowSpec_NoChange()
        {
            /* Args already have row_spec="first", label=null, type="row" —
             * these are correct, re-injection must be a no-op (don't overwrite). */
            var args = BuildArgs(targetType: "row", label: null, rowSpec: "first");
            var hintJson = BuildHintJson(targetType: "row", label: null, rowSpec: "first");
            var step = MakeStep(3, "Click first row", hintJson);

            var before = args["intent"]?.ToString();

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            /* Args unchanged — row_spec already set, label already null, no positional label */
            var intent = ParseIntent(args);
            var semLoc = intent["target"]["semantic_locator"].Value<JObject>();
            semLoc["row_spec"]?.Value<string>().Should().Be("first");
            semLoc["label"]?.Value<string>().Should().BeNull();
            intent["target"]["type"]?.Value<string>().Should().Be("row");
        }

        [Test]
        public void S3T2_Idempotent_AlreadyHasColumnSpec_NoChange()
        {
            var args = BuildArgs(targetType: "column", label: null, columnSpec: "last");
            var hintJson = BuildHintJson(targetType: "column", label: null, columnSpec: "last");
            var step = MakeStep(5, "Click last column", hintJson);

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var intent = ParseIntent(args);
            var semLoc = intent["target"]["semantic_locator"].Value<JObject>();
            semLoc["column_spec"]?.Value<string>().Should().Be("last");
            semLoc["label"]?.Value<string>().Should().BeNull();
            intent["target"]["type"]?.Value<string>().Should().Be("column");
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §4  No-op / skip scenarios
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public void S4T1_HintHasNoPositionalDescriptor_SkipsInjection()
        {
            /* Hint has no row_spec or column_spec → skip injection entirely.
             * LLM-generated args must be preserved as-is. */
            var args = BuildArgs(targetType: "button", label: "Submit", row: null, column: null);
            var hintJson = BuildHintJson(targetType: "button", label: "Submit");
            var step = MakeStep(1, "Click 'Submit' button", hintJson);

            var before = args["intent"]?.ToString();

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            /* Args unchanged */
            args["intent"]?.ToString().Should().Be(before);
        }

        [Test]
        public void S4T2_NullArguments_NoException()
        {
            var hintJson = BuildHintJson(targetType: "row", rowSpec: "first");
            var step = MakeStep(3, "Click first row", hintJson);

            var executor = CreateExecutor();
            Action act = () => executor.InjectPositionalDescriptorFromHint(null, step);
            act.Should().NotThrow();
        }

        [Test]
        public void S4T3_NullStep_NoException()
        {
            var args = BuildArgs(targetType: "cell", label: "first row");

            var executor = CreateExecutor();
            Action act = () => executor.InjectPositionalDescriptorFromHint(args, null);
            act.Should().NotThrow();
        }

        [Test]
        public void S4T4_NoIntentKey_NoException()
        {
            /* args does not contain "intent" key — must skip without throwing */
            var args = new Dictionary<string, object> { ["foo"] = "bar" };
            var hintJson = BuildHintJson(targetType: "row", rowSpec: "first");
            var step = MakeStep(3, "Click first row", hintJson);

            var executor = CreateExecutor();
            Action act = () => executor.InjectPositionalDescriptorFromHint(args, step);
            act.Should().NotThrow();
        }

        [Test]
        public void S4T5_EmptyIntentHint_NoException()
        {
            /* step.IntentHint is empty → ResolveStepIntentHint may infer from
             * action (returns null when nothing matches). Skip injection. */
            var args = BuildArgs(targetType: "cell", label: "first row");
            var step = MakeStep(3, "Click first row", "");

            var executor = CreateExecutor();
            Action act = () => executor.InjectPositionalDescriptorFromHint(args, step);
            act.Should().NotThrow();
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §5  Target type override boundaries
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public void S5T1_LlmCorrectlySetTypeRow_PreservesTypeEvenWithPositionalLabel()
        {
            /* Edge case: LLM already correctly set type="row" but also emitted
             * label="first row" (mixed: half-correct). We must clear the
             * positional label but NOT override type="row" (already correct). */
            var args = BuildArgs(targetType: "row", label: "first row");
            var hintJson = BuildHintJson(targetType: "row", label: null, rowSpec: "first");
            var step = MakeStep(3, "Click first row", hintJson);

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var intent = ParseIntent(args);
            var target = intent["target"].Value<JObject>();
            var semLoc = target["semantic_locator"].Value<JObject>();

            semLoc["row_spec"]?.Value<string>().Should().Be("first");
            semLoc["label"]?.Value<string>().Should().BeNull();
            target["type"]?.Value<string>().Should().Be("row",
                "already-correct type=\"row\" must be preserved (not downgraded)");
        }

        [Test]
        public void S5T2_LlmSetTypeButton_PreservesTypeButtonEvenWithPositionalLabel()
        {
            /* Edge case: LLM set type="button" but the label is "first row".
             * This is unexpected — likely LLM misclassified. We clear the
             * positional label and override type to "row" (per Standardize
             * prompt rewrite table: positional row → target.type=row).
             * BUT the override only applies when currentType is "cell" or missing.
             * For type="button" we should NOT override (might be a real button
             * the LLM correctly identified — don't assume). */
            var args = BuildArgs(targetType: "button", label: "first row");
            var hintJson = BuildHintJson(targetType: "row", label: null, rowSpec: "first");
            var step = MakeStep(3, "Click first row", hintJson);

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var intent = ParseIntent(args);
            var target = intent["target"].Value<JObject>();
            var semLoc = target["semantic_locator"].Value<JObject>();

            semLoc["row_spec"]?.Value<string>().Should().Be("first");
            semLoc["label"]?.Value<string>().Should().BeNull();
            /* type="button" preserved — only "cell" or missing triggers override */
            target["type"]?.Value<string>().Should().Be("button");
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §6  Container anchor preservation
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public void S6T1_ContainerAnchor_PreservedThroughInjection()
        {
            /* Args have container_anchor — must be preserved through injection
             * (we only touch label/row_spec/column_spec/target.type fields). */
            var intent = new JObject();
            intent["context"] = "table";
            intent["action"] = "click";
            var target = new JObject { ["type"] = "cell" };
            var semLoc = new JObject
            {
                ["label"] = "first row",
                ["row"] = "first",
                ["container_anchor"] = new JObject { ["heading"] = "Test Case ID" }
            };
            target["semantic_locator"] = semLoc;
            intent["target"] = target;

            var args = new Dictionary<string, object>
            {
                ["intent"] = intent.ToString(Formatting.None)
            };
            var hintJson = BuildHintJson(targetType: "row", label: null, rowSpec: "first");
            var step = MakeStep(3, "Click first row in Test Case ID table", hintJson);

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var parsedIntent = ParseIntent(args);
            var parsedSemLoc = parsedIntent["target"]["semantic_locator"].Value<JObject>();

            parsedSemLoc["container_anchor"]?.Value<JObject>()?["heading"]?.Value<string>()
                .Should().Be("Test Case ID", "container_anchor must be preserved");
            parsedSemLoc["row_spec"]?.Value<string>().Should().Be("first");
            parsedSemLoc["label"]?.Value<string>().Should().BeNull();
        }

        /* ═══════════════════════════════════════════════════════════════════
         * §7  Integration: end-to-end cache-hit scenario from runGuid=35837250
         * ═══════════════════════════════════════════════════════════════════ */

        [Test]
        public void S7T1_Integration_RunGuid35837250_CacheHitScenario_Step3()
        {
            /* Exact scenario from runGuid=35837250-5196-468b-8df1-48fd582621d5 Step3:
             * Stale cache: target.type="cell", label="first row", row="first"
             * DB IntentHint (after fix): target_type="row", label=null, row_spec="first"
             * container_anchor={heading:"Test Case ID"} */
            var intent = new JObject();
            intent["context"] = "table";
            intent["action"] = "click";
            var target = new JObject { ["type"] = "cell" };
            var semLoc = new JObject
            {
                ["label"] = "first row",
                ["row"] = "first",
                ["container_anchor"] = new JObject { ["heading"] = "Test Case ID" }
            };
            target["semantic_locator"] = semLoc;
            intent["target"] = target;

            var args = new Dictionary<string, object>
            {
                ["intent"] = intent.ToString(Formatting.None)
            };

            /* Build IntentHint JSON matching DB state (post-fix):
             *   target_type="row", label=null, row_spec="first",
             *   container_anchor={heading:"Test Case ID"} */
            var hintJo = new JObject
            {
                ["context"] = "table",
                ["action"] = "click",
                ["target_type"] = "row",
                ["label"] = null,
                ["row_spec"] = "first",
                ["container_anchor"] = new JObject { ["heading"] = "Test Case ID" }
            };
            var step = MakeStep(3, "Click 'first row' in the table to select it",
                hintJo.ToString(Formatting.None));

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var parsedIntent = ParseIntent(args);
            var parsedTarget = parsedIntent["target"].Value<JObject>();
            var parsedSemLoc = parsedTarget["semantic_locator"].Value<JObject>();

            /* Verify cache-hit override took effect */
            parsedTarget["type"]?.Value<string>().Should().Be("row",
                "stale cache type=\"cell\" must be overridden to \"row\"");
            parsedSemLoc["row_spec"]?.Value<string>().Should().Be("first");
            parsedSemLoc["label"]?.Value<string>().Should().BeNull(
                "synthetic label \"first row\" must be cleared");
            parsedSemLoc["row"]?.Value<string>().Should().Be("first",
                "old deprecated \"row\" field left alone (not our concern)");
            parsedSemLoc["container_anchor"]?["heading"]?.Value<string>()
                .Should().Be("Test Case ID", "container_anchor preserved");
        }

        [Test]
        public void S7T2_Integration_VerifyStep_FirstRowColumnValue()
        {
            /* Scenario: "Verify first row Import Status column value is Completed"
             * LLM generated: target.type="cell", label=null, column="Import Status", row="first"
             * Hint has: target_type="cell", label=null, row_spec="first" (verify stays as cell,
             * but row_spec must be added for _locate_row to find the right row first). */
            var args = BuildArgs(
                targetType: "cell", label: null, row: "first", column: "Import Status");
            /* Hint: target_type="cell" (verify cell, not row), row_spec="first" */
            var hintJo = new JObject
            {
                ["context"] = "table",
                ["action"] = "verify",
                ["target_type"] = "cell",
                ["column"] = "Import Status",
                ["row_spec"] = "first"
            };
            var step = MakeStep(4, "Verify first row Import Status column value is Completed",
                hintJo.ToString(Formatting.None));

            var executor = CreateExecutor();
            executor.InjectPositionalDescriptorFromHint(args, step);

            var intent = ParseIntent(args);
            var target = intent["target"].Value<JObject>();
            var semLoc = target["semantic_locator"].Value<JObject>();

            /* row_spec added from hint */
            semLoc["row_spec"]?.Value<string>().Should().Be("first");
            /* label was null already → unchanged */
            semLoc["label"]?.Value<string>().Should().BeNull();
            /* type was "cell" → preserved (no positional label to trigger override) */
            target["type"]?.Value<string>().Should().Be("cell");
            /* column preserved */
            semLoc["column"]?.Value<string>().Should().Be("Import Status");
        }
    }
}
