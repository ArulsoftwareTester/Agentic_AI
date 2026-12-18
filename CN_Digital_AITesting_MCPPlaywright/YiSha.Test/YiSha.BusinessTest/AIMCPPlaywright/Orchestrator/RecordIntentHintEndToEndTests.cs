using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// End-to-end pipeline tests for record_intenthint field survival.
    ///
    /// These tests verify the COMPLETE data flow from recorder output to FastPath
    /// execution-ready intent JSON:
    ///
    ///   1. Recorder produces JSON with record_intenthint (JSON string with
    ///      nested recorded_locator + container_anchor)
    ///   2. Standardize pass (LLM) produces output WITHOUT recorder fields
    ///      (simulating LLM dropping them)
    ///   3. PreserveRecorderFieldsThroughStandardization re-injects recorder
    ///      fields into the output
    ///   4. OrchestratorStepParser.ParseStandardizedSteps parses the output
    ///      into List<TestStep>
    ///   5. TestStep.RecordIntentHint is populated
    ///   6. FastPath merge logic extracts recorded_locator + container_anchor
    ///      from step.RecordIntentHint and injects into cached IntentHintJson
    ///   7. Final intent JSON has recorded_locator + container_anchor ready
    ///      for MCP template's _locate_by_recorded_locator
    ///
    /// Key invariant: record_intenthint must NEVER be lost or overwritten by
    /// the standardize pass. It is the authoritative source of recorder-captured
    /// selector data.
    /// </summary>
    [TestFixture]
    public class RecordIntentHintEndToEndTests
    {
        private static MethodInfo _preserveMethod;
        private static MethodInfo PreserveMethod
        {
            get
            {
                if (_preserveMethod == null)
                {
                    /* P-Fix-ReflectionAmbiguous: GetMethod(name, BindingFlags) throws
                     * AmbiguousMatchException when the method has overloads (2-arg and 3-arg).
                     * Use GetMethod(name, bindingAttr, null, types, null) to disambiguate.
                     * Tests target the 2-arg overload (the 3-arg is a wrapper that adds fallbackJson). */
                    _preserveMethod = typeof(OrchestratorEngine).GetMethod(
                        "PreserveRecorderFieldsThroughStandardization",
                        BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static,
                        null,
                        new[] { typeof(string), typeof(string) },
                        null);
                }
                _preserveMethod.Should().NotBeNull();
                return _preserveMethod;
            }
        }

        private static string InvokePreserve(string inputJson, string outputJson)
        {
            return (string)PreserveMethod.Invoke(null, new object[] { inputJson, outputJson });
        }

        // ─── Helpers ───────────────────────────────────────────────────────

        /// <summary>
        /// Build a TestStepComplete JSON simulating MCP recorder output.
        /// record_intenthint is a JSON STRING (real DB format).
        /// </summary>
        private static string BuildRecorderOutput(
            int stepNo,
            string action,
            string recordIntentHintJson,
            string intentHintAction = "click")
        {
            var steps = new JArray();
            var step = new JObject
            {
                ["step_no"] = stepNo,
                ["action"] = action,
                ["expectation"] = "",
            };
            // record_intenthint: JSON string (MCP nl_converter format)
            step["record_intenthint"] = recordIntentHintJson;
            // intent_hint (camelCase): basic structure without recorder fields
            step["intent_hint"] = new JObject
            {
                ["action"] = intentHintAction,
                ["target_type"] = "button"
            };
            steps.Add(step);
            return new JObject { ["steps"] = steps }.ToString(Formatting.None);
        }

        /// <summary>
        /// Build LLM-standardized output (simulating what OpenAI returns).
        /// CRITICAL: LLM does NOT know about record_intenthint, so it drops it.
        /// The intent_hint has standardized structure but NO recorder fields.
        /// </summary>
        private static string BuildLlmStandardizedOutput(
            int stepNo,
            string action,
            string label = "",
            string actionType = "click",
            string targetType = "button")
        {
            var steps = new JArray();
            var step = new JObject
            {
                ["step_no"] = stepNo,
                ["action"] = action,
                ["expectation"] = "",
            };
            var hint = new JObject
            {
                ["action"] = actionType,
                ["target_type"] = targetType,
            };
            if (!string.IsNullOrEmpty(label))
                hint["label"] = label;
            hint["target"] = new JObject
            {
                ["type"] = targetType,
                ["semantic_locator"] = new JObject { ["context"] = "page" }
            };
            step["intent_hint"] = hint;
            steps.Add(step);
            return new JObject { ["steps"] = steps }.ToString(Formatting.None);
        }

        // ─── Test 1: Full pipeline — recorder output survives standardization ───

        /// <summary>
        /// E2E-1: Full pipeline — record_intenthint survives standardize pass.
        ///
        /// Scenario: recorder captured a switch button inside a card with heading.
        /// record_intenthint has recorded_locator + container_anchor.
        /// LLM standardize pass drops record_intenthint (doesn't know about it).
        /// PreserveRecorderFields must re-inject BOTH:
        ///   - record_intenthint field (immutable, preserved verbatim)
        ///   - recorded_locator + container_anchor into intent_hint
        /// </summary>
        [Test]
        public void E2E_RecorderFields_SurviveStandardizePass_FullPipeline()
        {
            // ── Step 1: Build recorder output ──
            var recordHintJson = "{\"action\":\"click\",\"target\":{"
                + "\"type\":\"switch\","
                + "\"semantic_locator\":{"
                + "\"context\":\"page\","
                + "\"recorded_locator\":{\"css_selector\":\"button.peer.h-6.w-11\",\"ordinal_index\":0},"
                + "\"container_anchor\":{\"heading\":\"QA\",\"heading_tag\":\"h3\","
                + "\"card_selector\":\"div.rounded-lg.border:has(h3:has-text(\\\"QA\\\"))\"}"
                + "}}}";
            var recorderOutput = BuildRecorderOutput(
                stepNo: 3,
                action: "Click 'QA' card toggle switch",
                recordIntentHintJson: recordHintJson);

            // ── Step 2: Build LLM standardized output (drops record_intenthint) ──
            var llmOutput = BuildLlmStandardizedOutput(
                stepNo: 3,
                action: "Click 'QA' card toggle switch",
                label: "QA",
                actionType: "click",
                targetType: "switch");

            // ── Step 3: Run PreserveRecorderFieldsThroughStandardization ──
            var standardized = InvokePreserve(recorderOutput, llmOutput);
            var standardizedObj = JObject.Parse(standardized);
            var stdStep = standardizedObj["steps"][0];

            // ── Verify: record_intenthint preserved in output ──
            var preservedRecordHint = stdStep["record_intenthint"];
            preservedRecordHint.Should().NotBeNull(
                "record_intenthint must survive standardization (immutable field)");
            preservedRecordHint.Type.Should().Be(JTokenType.String,
                "record_intenthint is stored as JSON string");

            // ── Verify: intent_hint has recorded_locator injected ──
            var hint = stdStep["intent_hint"] as JObject;
            hint.Should().NotBeNull();
            var injectedRl = hint["recorded_locator"];
            injectedRl.Should().NotBeNull(
                "recorded_locator must be injected into intent_hint");
            injectedRl["css_selector"].Value<string>().Should().Be("button.peer.h-6.w-11");
            injectedRl["ordinal_index"].Value<int>().Should().Be(0);

            // ── Verify: intent_hint has container_anchor injected ──
            var injectedAnchor = hint["container_anchor"];
            injectedAnchor.Should().NotBeNull(
                "container_anchor must be injected into intent_hint");
            injectedAnchor["heading"].Value<string>().Should().Be("QA");
            injectedAnchor["heading_tag"].Value<string>().Should().Be("h3");
            injectedAnchor["card_selector"].Value<string>().Should().Contain("div.rounded-lg.border");

            // ── Step 4: Parse via OrchestratorStepParser ──
            var testSteps = OrchestratorStepParser.ParseStandardizedSteps(standardized);
            testSteps.Should().NotBeNull();
            testSteps.Count.Should().Be(1);
            var testStep = testSteps[0];

            // ── Verify: TestStep.RecordIntentHint is populated ──
            testStep.RecordIntentHint.Should().NotBeNullOrEmpty(
                "TestStep.RecordIntentHint must be populated from record_intenthint field");
            testStep.IntentHint.Should().NotBeNullOrEmpty(
                "TestStep.IntentHint must be populated from intent_hint field");

            // ── Verify: RecordIntentHint contains the recorder data ──
            var parsedRecordHint = JObject.Parse(testStep.RecordIntentHint);
            var parsedRl = parsedRecordHint["target"]?["semantic_locator"]?["recorded_locator"];
            parsedRl.Should().NotBeNull("RecordIntentHint must contain recorded_locator");
            parsedRl["css_selector"].Value<string>().Should().Be("button.peer.h-6.w-11");
        }

        // ─── Test 2: FastPath merge simulation — recorder selectors reach execution ───

        /// <summary>
        /// E2E-2: FastPath merge — recorder selectors injected into cached IntentHintJson.
        ///
        /// After standardization, FastPath queries CapabilityLearned and gets a cached
        /// IntentHintJson (without recorder fields). The merge logic must extract
        /// recorded_locator + container_anchor from step.RecordIntentHint and inject
        /// them into the cached JSON, so MCP template's _locate_by_recorded_locator
        /// can use them.
        /// </summary>
        [Test]
        public void E2E_FastPathMerge_InjectsRecorderSelectors_IntoCachedIntent()
        {
            // ── Step 1: Build recorder output ──
            var recordHintJson = "{\"action\":\"click\",\"target\":{"
                + "\"type\":\"button\","
                + "\"semantic_locator\":{"
                + "\"recorded_locator\":{\"css_selector\":\"button#edit-multiplier\",\"ordinal_index\":0}"
                + "}}}";
            var recorderOutput = BuildRecorderOutput(
                stepNo: 4,
                action: "Click 'Edit Multiplier' button",
                recordIntentHintJson: recordHintJson);

            // ── Step 2: Standardize ──
            var llmOutput = BuildLlmStandardizedOutput(
                stepNo: 4, action: "Click 'Edit Multiplier' button",
                label: "Edit Multiplier");
            var standardized = InvokePreserve(recorderOutput, llmOutput);

            // ── Step 3: Parse to TestStep ──
            var testSteps = OrchestratorStepParser.ParseStandardizedSteps(standardized);
            var testStep = testSteps[0];
            testStep.RecordIntentHint.Should().NotBeNullOrEmpty();

            // ── Step 4: Simulate FastPath merge logic (from OrchestratorStepExecutor L2154-2190) ──
            // Cached IntentHintJson from CapabilityLearned (no recorder fields)
            var cachedIntentJson = "{\"action\":\"click\",\"target_type\":\"button\","
                + "\"label\":\"Edit Multiplier\",\"context\":\"page\"}";
            var learnedJo = JObject.Parse(cachedIntentJson);

            // Merge: extract from step.RecordIntentHint
            var recordJo = JObject.Parse(testStep.RecordIntentHint);
            bool merged = false;

            // Extract recorded_locator (top-level or nested)
            var recRl = recordJo["recorded_locator"]
                ?? recordJo["target"]?["semantic_locator"]?["recorded_locator"];
            if (recRl != null && learnedJo["recorded_locator"] == null)
            {
                var nestedRl = learnedJo["target"]?["semantic_locator"]?["recorded_locator"];
                if (nestedRl == null)
                {
                    learnedJo["recorded_locator"] = recRl.DeepClone();
                    merged = true;
                }
            }

            // Extract container_anchor (top-level or nested)
            var recAnchor = recordJo["container_anchor"]
                ?? recordJo["target"]?["semantic_locator"]?["container_anchor"];
            if (recAnchor != null && learnedJo["container_anchor"] == null)
            {
                var nestedAnchor = learnedJo["target"]?["semantic_locator"]?["container_anchor"];
                if (nestedAnchor == null)
                {
                    learnedJo["container_anchor"] = recAnchor.DeepClone();
                    merged = true;
                }
            }

            // ── Verify: merge happened ──
            merged.Should().BeTrue("FastPath merge should inject recorder fields");
            var mergedJson = learnedJo.ToString(Formatting.None);

            // ── Verify: final intent JSON has recorded_locator ──
            var finalIntent = JObject.Parse(mergedJson);
            var finalRl = finalIntent["recorded_locator"];
            finalRl.Should().NotBeNull(
                "Final intent JSON must have recorded_locator for _locate_by_recorded_locator");
            finalRl["css_selector"].Value<string>().Should().Be("button#edit-multiplier");
            finalRl["ordinal_index"].Value<int>().Should().Be(0);

            // ── Verify: cached label is preserved (not overwritten by merge) ──
            finalIntent["label"].Value<string>().Should().Be("Edit Multiplier",
                "FastPath merge must not overwrite cached label");
            finalIntent["action"].Value<string>().Should().Be("click");
        }

        // ─── Test 3: Multiple steps — selective preservation ───

        /// <summary>
        /// E2E-3: Multiple steps with mixed recorder data.
        /// Step 1 (navigate) has NO record_intenthint.
        /// Step 2 (click) has record_intenthint with recorded_locator only.
        /// Step 3 (fill) has record_intenthint with container_anchor only.
        ///
        /// PreserveRecorderFields must selectively inject only the fields each step has.
        /// </summary>
        [Test]
        public void E2E_MultipleSteps_SelectivePreservation()
        {
            // ── Build recorder output: 3 steps with different recorder data ──
            var steps = new JArray();

            // Step 1: no record_intenthint (hand-written step)
            var step1 = new JObject
            {
                ["step_no"] = 1,
                ["action"] = "Navigate to centrifuge pricing page",
                ["expectation"] = "",
            };
            step1["intent_hint"] = new JObject { ["action"] = "navigate", ["target_type"] = "page" };
            steps.Add(step1);

            // Step 2: has record_intenthint with recorded_locator
            var step2RecordHint = "{\"action\":\"click\",\"target\":{"
                + "\"semantic_locator\":{\"recorded_locator\":"
                + "{\"css_selector\":\"button.submit\",\"ordinal_index\":1}}}}";
            var step2 = new JObject
            {
                ["step_no"] = 2,
                ["action"] = "Click 'Submit' button",
                ["expectation"] = "",
            };
            step2["record_intenthint"] = step2RecordHint;
            step2["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" };
            steps.Add(step2);

            // Step 3: has record_intenthint with container_anchor only
            var step3RecordHint = "{\"action\":\"fill\",\"target\":{"
                + "\"semantic_locator\":{\"container_anchor\":"
                + "{\"heading\":\"Rate Configuration\"}}}}";
            var step3 = new JObject
            {
                ["step_no"] = 3,
                ["action"] = "Fill 'Base Rate' input with '100'",
                ["expectation"] = "",
            };
            step3["record_intenthint"] = step3RecordHint;
            step3["intent_hint"] = new JObject { ["action"] = "fill", ["target_type"] = "input" };
            steps.Add(step3);

            var recorderOutput = new JObject { ["steps"] = steps }.ToString(Formatting.None);

            // ── Build LLM output: 3 steps, NO recorder fields ──
            var llmSteps = new JArray();
            for (int i = 1; i <= 3; i++)
            {
                var s = new JObject
                {
                    ["step_no"] = i,
                    ["action"] = $"Action {i}",
                    ["expectation"] = "",
                    ["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" }
                };
                llmSteps.Add(s);
            }
            var llmOutput = new JObject { ["steps"] = llmSteps }.ToString(Formatting.None);

            // ── Standardize ──
            var standardized = InvokePreserve(recorderOutput, llmOutput);
            var resultObj = JObject.Parse(standardized);
            var resultSteps = resultObj["steps"] as JArray;

            // ── Verify Step 1: no record_intenthint preserved ──
            var s1 = resultSteps[0];
            s1["record_intenthint"].Should().BeNull(
                "Step 1 had no record_intenthint, should not have one after standardization");
            (s1["intent_hint"] as JObject)["recorded_locator"].Should().BeNull();
            (s1["intent_hint"] as JObject)["container_anchor"].Should().BeNull();

            // ── Verify Step 2: recorded_locator injected, no container_anchor ──
            var s2 = resultSteps[1];
            s2["record_intenthint"].Should().NotBeNull("Step 2 record_intenthint preserved");
            var s2Hint = s2["intent_hint"] as JObject;
            s2Hint["recorded_locator"].Should().NotBeNull("Step 2 recorded_locator injected");
            s2Hint["recorded_locator"]["css_selector"].Value<string>().Should().Be("button.submit");
            s2Hint["container_anchor"].Should().BeNull("Step 2 had no container_anchor");

            // ── Verify Step 3: container_anchor injected, no recorded_locator ──
            var s3 = resultSteps[2];
            s3["record_intenthint"].Should().NotBeNull("Step 3 record_intenthint preserved");
            var s3Hint = s3["intent_hint"] as JObject;
            s3Hint["container_anchor"].Should().NotBeNull("Step 3 container_anchor injected");
            s3Hint["container_anchor"]["heading"].Value<string>().Should().Be("Rate Configuration");
            s3Hint["recorded_locator"].Should().BeNull("Step 3 had no recorded_locator");
        }

        // ─── Test 4: record_intenthint NOT overwritten by second standardization ───

        /// <summary>
        /// E2E-4: Double standardization — record_intenthint must NOT be overwritten.
        ///
        /// Scenario: first standardization produces output with record_intenthint.
        /// If the output is re-standardized (e.g., user clicks Run Standard again),
        /// the second pass must preserve record_intenthint from the first pass's output.
        /// </summary>
        [Test]
        public void E2E_DoubleStandardization_RecordIntentHint_NotOverwritten()
        {
            // ── First pass: recorder output → standardized ──
            var recordHintJson = "{\"action\":\"click\",\"target\":{"
                + "\"semantic_locator\":{\"recorded_locator\":"
                + "{\"css_selector\":\"button#save\"}}}}";
            var recorderOutput = BuildRecorderOutput(
                stepNo: 1, action: "Click 'Save' button", recordIntentHintJson: recordHintJson);
            var llmOutput1 = BuildLlmStandardizedOutput(
                stepNo: 1, action: "Click 'Save' button", label: "Save");
            var firstPassOutput = InvokePreserve(recorderOutput, llmOutput1);

            // Verify first pass preserved record_intenthint
            var firstObj = JObject.Parse(firstPassOutput);
            firstObj["steps"][0]["record_intenthint"].Should().NotBeNull();

            // ── Second pass: first pass output → re-standardized ──
            // LLM produces new output (again drops record_intenthint)
            var llmOutput2 = BuildLlmStandardizedOutput(
                stepNo: 1, action: "Click 'Save' button", label: "Save");
            var secondPassOutput = InvokePreserve(firstPassOutput, llmOutput2);

            // ── Verify: record_intenthint still present after second pass ──
            var secondObj = JObject.Parse(secondPassOutput);
            var s1 = secondObj["steps"][0];
            s1["record_intenthint"].Should().NotBeNull(
                "record_intenthint must survive double standardization");

            // ── Verify: record_intenthint value is unchanged (not overwritten) ──
            var preservedHint = s1["record_intenthint"].Value<string>();
            preservedHint.Should().Contain("button#save",
                "record_intenthint value must be unchanged after second standardization");

            // ── Verify: recorded_locator still in intent_hint ──
            var hint = s1["intent_hint"] as JObject;
            hint["recorded_locator"].Should().NotBeNull(
                "recorded_locator must still be in intent_hint after second pass");
            hint["recorded_locator"]["css_selector"].Value<string>().Should().Be("button#save");
        }

        // ─── Test 5: record_intenthint as JObject (backward compatibility) ───

        /// <summary>
        /// E2E-5: When record_intenthint is a JObject (not string), pipeline still works.
        /// Some older code paths may store it as JObject; ParseHintToken handles both.
        /// </summary>
        [Test]
        public void E2E_RecordIntentHintAsObject_BackwardCompatibility()
        {
            // Build recorder output with record_intenthint as JObject
            var steps = new JArray();
            var step = new JObject
            {
                ["step_no"] = 1,
                ["action"] = "Click 'Toggle' switch",
                ["expectation"] = "",
            };
            var recordHintObj = new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["type"] = "switch",
                    ["semantic_locator"] = new JObject
                    {
                        ["recorded_locator"] = new JObject
                        {
                            ["css_selector"] = "button.toggle",
                            ["ordinal_index"] = 2
                        }
                    }
                }
            };
            step["record_intenthint"] = recordHintObj; // JObject, not string
            step["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" };
            steps.Add(step);
            var recorderOutput = new JObject { ["steps"] = steps }.ToString(Formatting.None);

            var llmOutput = BuildLlmStandardizedOutput(
                stepNo: 1, action: "Click 'Toggle' switch", label: "Toggle");
            var standardized = InvokePreserve(recorderOutput, llmOutput);

            var resultObj = JObject.Parse(standardized);
            var s1 = resultObj["steps"][0];

            // record_intenthint preserved (as JObject this time)
            s1["record_intenthint"].Should().NotBeNull();

            // recorded_locator injected into intent_hint
            var hint = s1["intent_hint"] as JObject;
            hint["recorded_locator"].Should().NotBeNull();
            hint["recorded_locator"]["css_selector"].Value<string>().Should().Be("button.toggle");
        }

        // ─── Test 6: Full pipeline → ParseSteps → FastPath merge → execution-ready ───

        /// <summary>
        /// E2E-6: Complete execution-ready pipeline.
        ///
        /// This test simulates the FULL flow that happens during a real run:
        /// 1. Recorder produces JSON with record_intenthint (selector data)
        /// 2. Standardize pass runs (LLM drops recorder fields)
        /// 3. PreserveRecorderFields re-injects them
        /// 4. OrchestratorStepParser parses to TestStep[]
        /// 5. FastPath merge injects selectors into cached IntentHintJson
        /// 6. Final JSON is execution-ready (has recorded_locator for MCP template)
        ///
        /// The final JSON should be directly consumable by MCP's
        /// _locate_by_recorded_locator function.
        /// </summary>
        [Test]
        public void E2E_FullPipeline_ExecutionReady_JsonForMcpTemplate()
        {
            // ── Build realistic recorder output (centrifuge_pricing Step 4) ──
            var recordHintJson = "{\"action\":\"click\",\"target\":{"
                + "\"type\":\"button\","
                + "\"text\":\"Edit Multiplier\","
                + "\"semantic_locator\":{"
                + "\"context\":\"page\","
                + "\"recorded_locator\":{"
                + "\"css_selector\":\"button:has-text(\\\"Edit Multiplier\\\")\","
                + "\"ordinal_index\":0,"
                + "\"depth_path\":\"div.card>div.card-body>button\","
                + "\"composite_key\":\"button|text=Edit Multiplier|0\""
                + "},"
                + "\"container_anchor\":{"
                + "\"heading\":\"Multiplier Configuration\","
                + "\"heading_tag\":\"h3\","
                + "\"card_selector\":\"div.rounded-lg:has(h3:has-text(\\\"Multiplier Configuration\\\"))\""
                + "}"
                + "}}}";
            var recorderOutput = BuildRecorderOutput(
                stepNo: 4,
                action: "Click 'Edit Multiplier' button",
                recordIntentHintJson: recordHintJson);

            // ── Build LLM output (drops recorder fields, keeps label) ──
            var llmOutput = BuildLlmStandardizedOutput(
                stepNo: 4,
                action: "Click 'Edit Multiplier' button",
                label: "Edit Multiplier",
                actionType: "click",
                targetType: "button");

            // ── Step 1: Standardize ──
            var standardized = InvokePreserve(recorderOutput, llmOutput);

            // ── Step 2: Parse to TestStep ──
            var testSteps = OrchestratorStepParser.ParseStandardizedSteps(standardized);
            testSteps.Count.Should().Be(1);
            var testStep = testSteps[0];
            testStep.StepNo.Should().Be(4);
            testStep.Action.Should().Be("Click 'Edit Multiplier' button");
            testStep.RecordIntentHint.Should().NotBeNullOrEmpty();
            testStep.IntentHint.Should().NotBeNullOrEmpty();

            // ── Step 3: Simulate FastPath merge ──
            // Cached IntentHintJson from CapabilityLearned
            var cachedJson = "{\"action\":\"click\",\"target_type\":\"button\","
                + "\"label\":\"Edit Multiplier\",\"context\":\"page\"}";
            var learnedJo = JObject.Parse(cachedJson);
            bool merged = false;

            // Merge recorder fields from step.RecordIntentHint
            var recordJo = JObject.Parse(testStep.RecordIntentHint);

            var recRl = recordJo["target"]?["semantic_locator"]?["recorded_locator"];
            if (recRl != null && learnedJo["recorded_locator"] == null)
            {
                learnedJo["recorded_locator"] = recRl.DeepClone();
                merged = true;
            }

            var recAnchor = recordJo["target"]?["semantic_locator"]?["container_anchor"];
            if (recAnchor != null && learnedJo["container_anchor"] == null)
            {
                learnedJo["container_anchor"] = recAnchor.DeepClone();
                merged = true;
            }

            merged.Should().BeTrue("FastPath merge should inject both selector fields");

            // ── Step 4: Verify final JSON is execution-ready ──
            var finalJson = learnedJo.ToString(Formatting.None);
            var final = JObject.Parse(finalJson);

            // Must have action + label (from cached)
            final["action"].Value<string>().Should().Be("click");
            final["label"].Value<string>().Should().Be("Edit Multiplier");

            // Must have recorded_locator (from recorder, injected by FastPath merge)
            var rl = final["recorded_locator"];
            rl.Should().NotBeNull("recorded_locator must be present for _locate_by_recorded_locator");
            rl["css_selector"].Value<string>().Should().Be("button:has-text(\"Edit Multiplier\")");
            rl["ordinal_index"].Value<int>().Should().Be(0);
            rl["depth_path"].Value<string>().Should().Be("div.card>div.card-body>button");
            rl["composite_key"].Value<string>().Should().Be("button|text=Edit Multiplier|0");

            // Must have container_anchor (from recorder, injected by FastPath merge)
            var anchor = final["container_anchor"];
            anchor.Should().NotBeNull("container_anchor must be present for _locate_in_card");
            anchor["heading"].Value<string>().Should().Be("Multiplier Configuration");
            anchor["heading_tag"].Value<string>().Should().Be("h3");
            anchor["card_selector"].Value<string>().Should().Contain("div.rounded-lg:has(h3");

            // ── Final assertion: JSON is serializable and complete ──
            // This simulates what gets passed to MCP structured_intent_executor
            Assert.DoesNotThrow(() => JObject.Parse(finalJson),
                "Final intent JSON must be valid JSON for MCP tool consumption");
        }

        // ─── Test 7: Empty record_intenthint — graceful handling ───

        /// <summary>
        /// E2E-7: Steps without record_intenthint (hand-written NL steps).
        /// These steps have only intent_hint (no recorder data).
        /// Pipeline must handle them gracefully — no injection, no crash.
        /// </summary>
        [Test]
        public void E2E_NoRecordIntentHint_HandWrittenStep_GracefulHandling()
        {
            // Build hand-written step (no record_intenthint)
            var steps = new JArray();
            var step = new JObject
            {
                ["step_no"] = 1,
                ["action"] = "Navigate to dashboard",
                ["expectation"] = "",
            };
            step["intent_hint"] = new JObject
            {
                ["action"] = "navigate",
                ["target_type"] = "page"
            };
            steps.Add(step);
            var recorderOutput = new JObject { ["steps"] = steps }.ToString(Formatting.None);

            var llmOutput = BuildLlmStandardizedOutput(
                stepNo: 1, action: "Navigate to dashboard", actionType: "navigate", targetType: "page");

            // Standardize should not crash, should not inject anything
            var standardized = InvokePreserve(recorderOutput, llmOutput);
            var resultObj = JObject.Parse(standardized);
            var s1 = resultObj["steps"][0];

            s1["record_intenthint"].Should().BeNull("hand-written step has no record_intenthint");
            var hint = s1["intent_hint"] as JObject;
            hint["recorded_locator"].Should().BeNull("no recorder data to inject");
            hint["container_anchor"].Should().BeNull("no recorder data to inject");

            // ParseSteps should work
            var testSteps = OrchestratorStepParser.ParseStandardizedSteps(standardized);
            testSteps.Count.Should().Be(1);
            testSteps[0].RecordIntentHint.Should().BeNullOrEmpty();
            testSteps[0].IntentHint.Should().NotBeNullOrEmpty();
        }

        // ─── Test 8: record_intenthint survives TestStepSaveMergeHelper edit ───

        /// <summary>
        /// E2E-8: When step text is UNCHANGED during save merge, record_intenthint
        /// is preserved. When step text CHANGES, record_intenthint is cleared.
        ///
        /// This tests TestStepSaveMergeHelper.MergeWithExisting behavior.
        /// </summary>
        [Test]
        public void E2E_SaveMerge_PreservesOrClears_RecordIntentHint_BasedOnTextEdit()
        {
            var recordHintJson = "{\"action\":\"click\",\"target\":{"
                + "\"semantic_locator\":{\"recorded_locator\":"
                + "{\"css_selector\":\"button.save\"}}}}";

            // ── Case 1: step text unchanged → record_intenthint preserved ──
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new
                    {
                        step_no = 1,
                        action = "Click 'Save' button",
                        expectation = "",
                        record_intenthint = recordHintJson
                    }
                }
            }));
            var incomingUnchanged = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new { step_no = 1, action = "Click 'Save' button", expectation = "" }
                }
            }));
            var mergedUnchanged = TestStepSaveMergeHelper.MergeWithExisting(existing, incomingUnchanged);
            var unchangedObj = JObject.Parse(SecurityHelper.Base64Decoded(mergedUnchanged));
            unchangedObj["steps"][0]["record_intenthint"]?.Value<string>().Should().Be(recordHintJson,
                "record_intenthint must be preserved when step text is unchanged");

            // ── Case 2: step text changed → record_intenthint cleared ──
            var incomingChanged = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[]
                {
                    new { step_no = 1, action = "Click 'Submit' button", expectation = "" }
                }
            }));
            var mergedChanged = TestStepSaveMergeHelper.MergeWithExisting(existing, incomingChanged);
            var changedObj = JObject.Parse(SecurityHelper.Base64Decoded(mergedChanged));
            changedObj["steps"][0]["record_intenthint"].Should().BeNull(
                "record_intenthint must be cleared when step text changes (recorder data is stale)");
        }
    }
}
