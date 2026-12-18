using System.Linq;
using System.Reflection;
using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Unit tests for OrchestratorEngine.PreserveRecorderFieldsThroughStandardization
    /// (private static method) — re-injects recorder-captured fields (recorded_locator,
    /// container_anchor) that the LLM may strip during re-standardization.
    ///
    /// Uses reflection to invoke the private static method directly for precise
    /// edge-case coverage without needing to mock the full LLM call chain.
    ///
    /// JSON strings are built via JObject to avoid manual brace-counting errors.
    ///
    /// Spec: recorder-selector-first-location/spec.md "Recorded Locator in IntentHint"
    ///   — "recorded_locator survives through StandardizeTestStepsForRunStandardAsync"
    /// </summary>
    [TestFixture]
    public class PreserveRecorderFieldsTests
    {
        private static MethodInfo _methodInfo;

        private static MethodInfo GetMethod()
        {
            if (_methodInfo == null)
            {
                /* GetMethod returns the first overload — we need the 2-arg one
                 * (Plan-A added a 3-arg overload, causing AmbiguousMatchException). */
                var methods = typeof(OrchestratorEngine).GetMethods(
                    BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static);
                _methodInfo = methods.First(m =>
                    m.Name == "PreserveRecorderFieldsThroughStandardization"
                    && m.GetParameters().Length == 2);
            }
            _methodInfo.Should().NotBeNull(
                "PreserveRecorderFieldsThroughStandardization (2-arg) must exist as a private static method");
            return _methodInfo;
        }

        /// <summary>
        /// Invoke PreserveRecorderFieldsThroughStandardization via reflection.
        /// </summary>
        private static string Invoke(string inputJson, string outputJson)
        {
            var method = GetMethod();
            return (string)method.Invoke(null, new object[] { inputJson, outputJson });
        }

        // ---- JSON builders (avoid manual brace counting) ----

        /// <summary>Build a steps JSON object with the given step objects.</summary>
        private static string BuildStepsJson(params JObject[] steps)
        {
            var arr = new JArray(steps);
            var root = new JObject { ["steps"] = arr };
            return root.ToString(Formatting.None);
        }

        /// <summary>Build a step JObject with the given intent_hint JObject.</summary>
        private static JObject BuildStep(int stepNo, JObject intentHint)
        {
            var step = new JObject { ["step_no"] = stepNo };
            if (intentHint != null) step["intent_hint"] = intentHint;
            return step;
        }

        /// <summary>Build an intent_hint with a top-level recorded_locator.</summary>
        private static JObject HintWithTopLevelRecordedLocator(string cssSelector)
        {
            var hint = new JObject { ["action"] = "click" };
            hint["recorded_locator"] = new JObject { ["css_selector"] = cssSelector };
            return hint;
        }

        /// <summary>Build an intent_hint with a nested recorded_locator (target.semantic_locator).</summary>
        private static JObject HintWithNestedRecordedLocator(string cssSelector)
        {
            var hint = new JObject { ["action"] = "click" };
            var rl = new JObject { ["css_selector"] = cssSelector };
            var sl = new JObject { ["recorded_locator"] = rl };
            var target = new JObject { ["semantic_locator"] = sl };
            hint["target"] = target;
            return hint;
        }

        /// <summary>Build an intent_hint with a top-level container_anchor.</summary>
        private static JObject HintWithTopLevelContainerAnchor(string heading)
        {
            var hint = new JObject { ["action"] = "toggle" };
            hint["container_anchor"] = new JObject { ["heading"] = heading };
            return hint;
        }

        /// <summary>Build an intent_hint with a nested container_anchor (target.semantic_locator).</summary>
        private static JObject HintWithNestedContainerAnchor(string heading)
        {
            var hint = new JObject { ["action"] = "toggle" };
            var anchor = new JObject { ["heading"] = heading };
            var sl = new JObject { ["container_anchor"] = anchor };
            var target = new JObject { ["semantic_locator"] = sl };
            hint["target"] = target;
            return hint;
        }

        /// <summary>Build a minimal intent_hint with just an action (no recorder fields).</summary>
        private static JObject HintWithActionOnly(string action)
        {
            return new JObject { ["action"] = action };
        }

        // ---- Null / empty guards ----

        [Test]
        public void NullInput_ReturnsOutputUnchanged()
        {
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));
            Invoke(null, output).Should().Be(output);
        }

        [Test]
        public void EmptyInput_ReturnsOutputUnchanged()
        {
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));
            Invoke("", output).Should().Be(output);
        }

        [Test]
        public void NullOutput_ReturnsNull()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));
            Invoke(input, null).Should().BeNull();
        }

        [Test]
        public void EmptyOutput_ReturnsEmpty()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));
            Invoke(input, "").Should().Be("");
        }

        // ---- No recorder fields in input ----

        [Test]
        public void InputWithoutRecorderFields_ReturnsOutputUnchanged()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));
            Invoke(input, output).Should().Be(output);
        }

        [Test]
        public void InputWithEmptySteps_ReturnsOutputUnchanged()
        {
            var input = BuildStepsJson();
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));
            Invoke(input, output).Should().Be(output);
        }

        // ---- recorded_locator injection ----

        [Test]
        public void RecordedLocator_TopLevelInInput_MissingInOutput_GetsInjected()
        {
            var inputHint = HintWithTopLevelRecordedLocator("button.save");
            ((JObject)inputHint["recorded_locator"])["ordinal_index"] = 2;
            var input = BuildStepsJson(BuildStep(1, inputHint));
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            rl.Should().NotBeNull();
            rl["css_selector"].Value<string>().Should().Be("button.save");
            rl["ordinal_index"].Value<int>().Should().Be(2);
        }

        [Test]
        public void RecordedLocator_NestedInInput_MissingInOutput_GetsInjected()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithNestedRecordedLocator("#go")));
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            rl.Should().NotBeNull();
            rl["css_selector"].Value<string>().Should().Be("#go");
        }

        [Test]
        public void RecordedLocator_AlreadyInOutput_NotOverwritten()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithTopLevelRecordedLocator("button.old")));
            var output = BuildStepsJson(BuildStep(1, HintWithTopLevelRecordedLocator("button.new")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            rl["css_selector"].Value<string>().Should().Be("button.new");
        }

        [Test]
        public void RecordedLocator_NestedAlreadyInOutput_NotOverwritten()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithTopLevelRecordedLocator("button.old")));
            var output = BuildStepsJson(BuildStep(1, HintWithNestedRecordedLocator("button.nested")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            // Top-level should NOT be added because nested path already has it
            var topLevel = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            topLevel.Should().BeNull();
            var nested = resultObj["steps"][0]["intent_hint"]["target"]["semantic_locator"]["recorded_locator"];
            nested["css_selector"].Value<string>().Should().Be("button.nested");
        }

        // ---- container_anchor injection ----

        [Test]
        public void ContainerAnchor_TopLevelInInput_MissingInOutput_GetsInjected()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithTopLevelContainerAnchor("QA")));
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("toggle")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var anchor = resultObj["steps"][0]["intent_hint"]["container_anchor"];
            anchor.Should().NotBeNull();
            anchor["heading"].Value<string>().Should().Be("QA");
        }

        [Test]
        public void ContainerAnchor_NestedInInput_MissingInOutput_GetsInjected()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithNestedContainerAnchor("Settings")));
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("toggle")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var anchor = resultObj["steps"][0]["intent_hint"]["container_anchor"];
            anchor.Should().NotBeNull();
            anchor["heading"].Value<string>().Should().Be("Settings");
        }

        [Test]
        public void ContainerAnchor_AlreadyInOutput_NotOverwritten()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithTopLevelContainerAnchor("Old")));
            var output = BuildStepsJson(BuildStep(1, HintWithTopLevelContainerAnchor("New")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var anchor = resultObj["steps"][0]["intent_hint"]["container_anchor"];
            anchor["heading"].Value<string>().Should().Be("New");
        }

        // ---- Both fields injected together ----

        [Test]
        public void BothRecordedLocatorAndContainerAnchor_BothInjected()
        {
            var inputHint = new JObject { ["action"] = "toggle" };
            inputHint["recorded_locator"] = new JObject { ["css_selector"] = "button.t" };
            inputHint["container_anchor"] = new JObject { ["heading"] = "QA" };
            var input = BuildStepsJson(BuildStep(1, inputHint));
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("toggle")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var hint = resultObj["steps"][0]["intent_hint"];
            hint["recorded_locator"].Should().NotBeNull();
            hint["recorded_locator"]["css_selector"].Value<string>().Should().Be("button.t");
            hint["container_anchor"].Should().NotBeNull();
            hint["container_anchor"]["heading"].Value<string>().Should().Be("QA");
        }

        // ---- Step matching by step_no ----

        [Test]
        public void MismatchedStepNo_NoInjection()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithTopLevelRecordedLocator("button.a")));
            var output = BuildStepsJson(BuildStep(2, HintWithActionOnly("click")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            rl.Should().BeNull();
        }

        [Test]
        public void MultipleSteps_OnlyMatchingStepGetsInjected()
        {
            var input = BuildStepsJson(
                BuildStep(1, HintWithTopLevelRecordedLocator("button.1")),
                BuildStep(2, HintWithActionOnly("fill")));
            var output = BuildStepsJson(
                BuildStep(1, HintWithActionOnly("click")),
                BuildStep(2, HintWithActionOnly("fill")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var step1 = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            step1.Should().NotBeNull();
            step1["css_selector"].Value<string>().Should().Be("button.1");
            var step2 = resultObj["steps"][1]["intent_hint"]["recorded_locator"];
            step2.Should().BeNull();
        }

        // ---- Output without intent_hint ----

        [Test]
        public void OutputStepWithoutIntentHint_SkippedNoInjection()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithTopLevelRecordedLocator("button.x")));
            // Step without intent_hint
            var output = BuildStepsJson(new JObject { ["step_no"] = 1, ["action"] = "click" });

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var step = resultObj["steps"][0];
            step["intent_hint"].Should().BeNull();
        }

        // ---- Input format: array vs object ----

        [Test]
        public void InputArrayFormat_ExtractedCorrectly()
        {
            // Build input as raw array [...] instead of {"steps":[...]}
            var stepObj = BuildStep(1, HintWithTopLevelRecordedLocator("button.arr"));
            var input = new JArray(stepObj).ToString(Formatting.None);
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            rl.Should().NotBeNull();
            rl["css_selector"].Value<string>().Should().Be("button.arr");
        }

        // ---- Malformed input ----

        [Test]
        public void MalformedInputJson_ReturnsOutputUnchanged()
        {
            var input = "not valid json {{{";
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));

            var result = Invoke(input, output);
            result.Should().Be(output);
        }

        [Test]
        public void MalformedOutputJson_ReturnsOutputUnchanged()
        {
            var input = BuildStepsJson(BuildStep(1, HintWithTopLevelRecordedLocator("btn")));
            var output = "not valid json {{{";

            var result = Invoke(input, output);
            result.Should().Be(output);
        }

        // ---- DeepClone verification ----

        [Test]
        public void InjectedFields_AreDeepClones_NotReferencesToInput()
        {
            var inputHint = new JObject { ["action"] = "click" };
            var rl = new JObject { ["css_selector"] = "button.go" };
            rl["nested"] = new JObject { ["depth"] = 1 };
            inputHint["recorded_locator"] = rl;
            var input = BuildStepsJson(BuildStep(1, inputHint));
            var output = BuildStepsJson(BuildStep(1, HintWithActionOnly("click")));

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var resultRl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            resultRl.Should().NotBeNull();
            resultRl["css_selector"].Value<string>().Should().Be("button.go");
            resultRl["nested"]["depth"].Value<int>().Should().Be(1);
        }
    }

    /// <summary>
    /// Real-world scenarios encountered on 2026-07-15: the MCP recorder stores
    /// record_intenthint (snake_case) as a JSON STRING (e.g.
    /// "{\"action\":\"click\",\"target\":{...}}"), not as a nested JObject.
    /// The original PreserveRecorderFieldsThroughStandardization only did
    /// `step["intent_hint"] as JObject`, which returned null for the string
    /// field and skipped all recorder-field preservation.
    ///
    /// These tests verify the fix: ParseHintToken handles both string and
    /// JObject inputs, and PreserveRecorderFieldsThroughStandardization
    /// prefers the snake_case "record_intenthint" (recorder output) over the
    /// camelCase "intent_hint" (standardize-pass output, may have lost
    /// recorder fields).
    ///
    /// P-Fix-RecordIntentHint: field renamed from "IntentHint" (PascalCase) to
    /// "record_intenthint" (snake_case) for semantic clarity. record_intenthint
    /// is IMMUTABLE — standardization must NOT overwrite it. When a user edits
    /// a step, TestStepSaveMergeHelper clears record_intenthint.
    /// </summary>
    [TestFixture]
    public class PreserveRecorderFieldsRealWorldTests
    {
        private static MethodInfo _methodInfo;

        private static MethodInfo GetMethod()
        {
            if (_methodInfo == null)
            {
                /* Plan-A added a 3-arg overload — select the 2-arg one explicitly. */
                var methods = typeof(OrchestratorEngine).GetMethods(
                    BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static);
                _methodInfo = methods.First(m =>
                    m.Name == "PreserveRecorderFieldsThroughStandardization"
                    && m.GetParameters().Length == 2);
            }
            _methodInfo.Should().NotBeNull();
            return _methodInfo;
        }

        private static string Invoke(string inputJson, string outputJson)
        {
            var method = GetMethod();
            return (string)method.Invoke(null, new object[] { inputJson, outputJson });
        }

        /// <summary>Build a step where record_intenthint is a JSON STRING (real DB format).</summary>
        private static JObject BuildStepWithStringRecordIntentHint(int stepNo, string recordIntentHintJson)
        {
            var step = new JObject { ["step_no"] = stepNo };
            // record_intenthint is a STRING, exactly like what MCP nl_converter produces
            step["record_intenthint"] = recordIntentHintJson;
            // intent_hint (camelCase) is the standardize-pass output (no recorder fields)
            step["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" };
            return step;
        }

        private static string BuildStepsJson(params JObject[] steps)
        {
            var arr = new JArray(steps);
            return new JObject { ["steps"] = arr }.ToString(Formatting.None);
        }

        [Test]
        public void RecordIntentHintAsString_WithNestedRecordedLocator_GetsInjected()
        {
            // Real DB format: record_intenthint is a JSON string with nested
            // target.semantic_locator.recorded_locator
            var recordHintStr = "{\"action\":\"click\",\"target\":{"
                + "\"type\":\"switch\","
                + "\"semantic_locator\":{\"context\":\"page\","
                + "\"recorded_locator\":{\"css_selector\":\"[role=\\\"switch\\\"]\",\"ordinal_index\":0}}}}";
            var input = BuildStepsJson(BuildStepWithStringRecordIntentHint(1, recordHintStr));
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click" }
            });

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            rl.Should().NotBeNull("recorder fields should be injected from record_intenthint string");
            rl["css_selector"].Value<string>().Should().Be("[role=\"switch\"]");
            rl["ordinal_index"].Value<int>().Should().Be(0);
        }

        [Test]
        public void RecordIntentHintAsString_WithNestedContainerAnchor_GetsInjected()
        {
            // Real DB format from centrifuge_pricing: container_anchor has heading + card_selector
            var recordHintStr = "{\"action\":\"click\",\"target\":{"
                + "\"semantic_locator\":{\"container_anchor\":{"
                + "\"heading\":\"Edit Adjustor\",\"heading_tag\":\"h2\","
                + "\"card_selector\":\"div.border:has(h2:has-text(\\\"Edit Adjustor\\\"))\"}}}}";
            var input = BuildStepsJson(BuildStepWithStringRecordIntentHint(1, recordHintStr));
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click" }
            });

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var anchor = resultObj["steps"][0]["intent_hint"]["container_anchor"];
            anchor.Should().NotBeNull();
            anchor["heading"].Value<string>().Should().Be("Edit Adjustor");
            anchor["heading_tag"].Value<string>().Should().Be("h2");
        }

        [Test]
        public void RecordIntentHintAsString_WithBothFields_BothInjected()
        {
            // Real DB format from Step 5 of runGuid=5a9608c5: both container_anchor
            // and recorded_locator nested under target.semantic_locator
            var recordHintStr = "{\"action\":\"click\",\"target\":{"
                + "\"type\":\"switch\","
                + "\"semantic_locator\":{"
                + "\"recorded_locator\":{\"css_selector\":\"button.x\",\"ordinal_index\":2},"
                + "\"container_anchor\":{\"heading\":\"Add New Adjustor\"}}}}";
            var input = BuildStepsJson(BuildStepWithStringRecordIntentHint(1, recordHintStr));
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click" }
            });

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            var anchor = resultObj["steps"][0]["intent_hint"]["container_anchor"];
            rl.Should().NotBeNull();
            rl["css_selector"].Value<string>().Should().Be("button.x");
            anchor.Should().NotBeNull();
            anchor["heading"].Value<string>().Should().Be("Add New Adjustor");
        }

        [Test]
        public void RecordIntentHintAsString_EmptyString_FallsBackToIntentHintCamelCase()
        {
            // When record_intenthint is empty string, should fall back to intent_hint (camelCase)
            var step = new JObject { ["step_no"] = 1 };
            step["record_intenthint"] = ""; // empty string
            // intent_hint (camelCase) has the recorder data
            var hint = new JObject { ["action"] = "click" };
            hint["recorded_locator"] = new JObject { ["css_selector"] = "button.fallback" };
            step["intent_hint"] = hint;
            var input = BuildStepsJson(step);
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click" }
            });

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            rl.Should().NotBeNull("should fall back to camelCase intent_hint");
            rl["css_selector"].Value<string>().Should().Be("button.fallback");
        }

        [Test]
        public void RecordIntentHintAsString_InvalidJson_FallsBackGracefully()
        {
            // Malformed JSON string should not crash; falls back to intent_hint
            var step = new JObject { ["step_no"] = 1 };
            step["record_intenthint"] = "not valid json {{{";
            var hint = new JObject { ["action"] = "click" };
            hint["recorded_locator"] = new JObject { ["css_selector"] = "button.valid" };
            step["intent_hint"] = hint;
            var input = BuildStepsJson(step);
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click" }
            });

            var result = Invoke(input, output);
            // Should not throw, should still extract from camelCase intent_hint
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            rl.Should().NotBeNull();
            rl["css_selector"].Value<string>().Should().Be("button.valid");
        }

        [Test]
        public void RecordIntentHintAsObject_StillWorks_BackwardCompatibility()
        {
            // When record_intenthint is already a JObject (not a string), should still work
            var step = new JObject { ["step_no"] = 1 };
            var hintObj = new JObject { ["action"] = "click" };
            hintObj["recorded_locator"] = new JObject { ["css_selector"] = "button.obj" };
            step["record_intenthint"] = hintObj; // JObject, not string
            var input = BuildStepsJson(step);
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click" }
            });

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            rl.Should().NotBeNull();
            rl["css_selector"].Value<string>().Should().Be("button.obj");
        }

        [Test]
        public void RecordIntentHintPreferredOverIntentHintCamelCase_WhenBothHaveRecorderFields()
        {
            // When both record_intenthint (string) and intent_hint (object) have recorder fields,
            // record_intenthint should be preferred (it's the recorder's fresh output)
            var recordHintStr = "{\"action\":\"click\",\"recorded_locator\":"
                + "{\"css_selector\":\"button.from-string\"}}";
            var step = new JObject { ["step_no"] = 1 };
            step["record_intenthint"] = recordHintStr;
            var camelHint = new JObject { ["action"] = "click" };
            camelHint["recorded_locator"] = new JObject { ["css_selector"] = "button.from-camel" };
            step["intent_hint"] = camelHint;
            var input = BuildStepsJson(step);
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click" }
            });

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            var rl = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            rl.Should().NotBeNull();
            // record_intenthint (string) should be preferred
            rl["css_selector"].Value<string>().Should().Be("button.from-string");
        }

        /// <summary>
        /// P-Fix-RecordIntentHint: record_intenthint field must survive standardization.
        /// The LLM output does not include record_intenthint, so
        /// PreserveRecorderFieldsThroughStandardization must copy it from input to output.
        /// </summary>
        [Test]
        public void RecordIntentHintField_PreservedInOutput_AfterStandardization()
        {
            // Input has record_intenthint; LLM output (simulated) does NOT have it.
            // After PreserveRecorderFields, output should have record_intenthint copied from input.
            var recordHintStr = "{\"action\":\"click\",\"target\":{"
                + "\"semantic_locator\":{\"recorded_locator\":"
                + "{\"css_selector\":\"button.rec\"}}}}";
            var input = BuildStepsJson(BuildStepWithStringRecordIntentHint(1, recordHintStr));
            // LLM output: has intent_hint but NO record_intenthint field
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" }
            });

            var result = Invoke(input, output);
            var resultObj = JObject.Parse(result);
            // record_intenthint should be preserved in the output
            var preserved = resultObj["steps"][0]["record_intenthint"];
            preserved.Should().NotBeNull("record_intenthint must survive standardization");
            // It should be the original string value (immutable)
            preserved.Type.Should().Be(JTokenType.String);
            var preservedStr = preserved.Value<string>();
            preservedStr.Should().Contain("button.rec");
        }
    }

    /// <summary>
    /// Plan-A unit tests for the 3-argument overload of
    /// PreserveRecorderFieldsThroughStandardization(input, output, fallback).
    ///
    /// The fallback parameter is TestCaseEntity.TestStepComplete — the immutable
    /// authoritative source of recorder-captured data. It breaks the
    /// "death loop" where input's record_intenthint was already stripped by a
    /// previous LLM pass, and the backup (= last run's standardized output,
    /// also stripped) couldn't restore it.
    /// </summary>
    [TestFixture]
    public class PreserveRecorderFieldsWithFallbackTests
    {
        private static MethodInfo _methodInfo2;

        private static MethodInfo GetMethod()
        {
            if (_methodInfo2 == null)
            {
                /* GetMethod returns the first overload — we need the 3-arg one. */
                var methods = typeof(OrchestratorEngine).GetMethods(
                    BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static);
                _methodInfo2 = methods.First(m =>
                    m.Name == "PreserveRecorderFieldsThroughStandardization"
                    && m.GetParameters().Length == 3);
            }
            _methodInfo2.Should().NotBeNull(
                "3-arg PreserveRecorderFieldsThroughStandardization(input, output, fallback) must exist (Plan-A)");
            return _methodInfo2;
        }

        private static string Invoke(string inputJson, string outputJson, string fallbackJson)
        {
            var method = GetMethod();
            return (string)method.Invoke(null, new object[] { inputJson, outputJson, fallbackJson });
        }

        private static string BuildStepsJson(params JObject[] steps)
        {
            var arr = new JArray(steps);
            return new JObject { ["steps"] = arr }.ToString(Formatting.None);
        }

        private static JObject BuildStepWithStringRecordIntentHint(int stepNo, string recordIntentHintJson)
        {
            var step = new JObject { ["step_no"] = stepNo };
            step["record_intenthint"] = recordIntentHintJson;
            step["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" };
            return step;
        }

        private static JObject BuildStepWithEmptyRecordIntentHint(int stepNo)
        {
            var step = new JObject { ["step_no"] = stepNo };
            /* Simulate "death loop": record_intenthint was stripped by previous LLM pass */
            step["record_intenthint"] = "";
            step["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" };
            return step;
        }

        /// <summary>
        /// Plan-A core test: when input's record_intenthint is empty (stripped by
        /// previous LLM pass), the 3-arg overload should recover it from the
        /// fallback (TestCaseEntity.TestStepComplete).
        ///
        /// This is the "death loop" fix: previously, backup = last run's output
        /// (also stripped), so record_intenthint could never be restored.
        /// </summary>
        [Test]
        public void PlanA_EmptyInputRecordIntentHint_RecoveredFromFallback()
        {
            // Arrange: input has EMPTY record_intenthint (death loop symptom)
            var input = BuildStepsJson(BuildStepWithEmptyRecordIntentHint(1));
            // Fallback (TestCaseEntity.TestStepComplete) has the original data
            var originalHint = "{\"action\":\"toggle\",\"target_type\":\"switch\","
                + "\"container_anchor\":{\"heading\":\"QA duties\",\"container_type\":\"container\"}}";
            var fallback = BuildStepsJson(BuildStepWithStringRecordIntentHint(1, originalHint));
            // LLM output (simulated): no recorder fields
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "toggle", ["target_type"] = "switch" }
            });

            // Act
            var result = Invoke(input, output, fallback);

            // Assert: record_intenthint should be recovered from fallback
            var resultObj = JObject.Parse(result);
            var recovered = resultObj["steps"][0]["record_intenthint"];
            recovered.Should().NotBeNull("Plan-A: record_intenthint must be recovered from fallback");
            recovered.Type.Should().Be(JTokenType.String);
            var recoveredStr = recovered.Value<string>();
            recoveredStr.Should().Contain("QA duties", "fallback heading must be restored");
            recoveredStr.Should().Contain("container_anchor", "container_anchor must be restored");

            // Assert: container_anchor should also be re-injected into intent_hint
            var intentHint = resultObj["steps"][0]["intent_hint"];
            var containerAnchor = intentHint["container_anchor"];
            containerAnchor.Should().NotBeNull("container_anchor must be re-injected into intent_hint");
            containerAnchor["heading"].Value<string>().Should().Be("QA duties");
        }

        /// <summary>
        /// Plan-A: when input has HEALTHY record_intenthint (not stripped),
        /// the fallback should be IGNORED — input is the authoritative source.
        /// </summary>
        [Test]
        public void PlanA_HealthyInputRecordIntentHint_FallbackIgnored()
        {
            // Arrange: input has real data
            var inputHint = "{\"action\":\"click\",\"recorded_locator\":{\"css_selector\":\"button.from-input\"}}";
            var input = BuildStepsJson(BuildStepWithStringRecordIntentHint(1, inputHint));
            // Fallback has DIFFERENT data (should NOT override input)
            var fallbackHint = "{\"action\":\"click\",\"recorded_locator\":{\"css_selector\":\"button.from-fallback\"}}";
            var fallback = BuildStepsJson(BuildStepWithStringRecordIntentHint(1, fallbackHint));
            // LLM output
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" }
            });

            // Act
            var result = Invoke(input, output, fallback);

            // Assert: output should use INPUT's value, not fallback's
            var resultObj = JObject.Parse(result);
            var recordHint = resultObj["steps"][0]["record_intenthint"].Value<string>();
            recordHint.Should().Contain("button.from-input", "input is authoritative when non-empty");
            recordHint.Should().NotContain("button.from-fallback", "fallback must not override healthy input");

            var recordedLocator = resultObj["steps"][0]["intent_hint"]["recorded_locator"];
            recordedLocator["css_selector"].Value<string>().Should().Be("button.from-input");
        }

        /// <summary>
        /// Plan-A: when fallbackJson is null, the 3-arg overload should behave
        /// exactly like the 2-arg version (no crash, no recovery).
        /// </summary>
        [Test]
        public void PlanA_NullFallback_BehavesLikeTwoArgVersion()
        {
            // Arrange: input has data, no fallback
            var inputHint = "{\"action\":\"click\",\"recorded_locator\":{\"css_selector\":\"button.x\"}}";
            var input = BuildStepsJson(BuildStepWithStringRecordIntentHint(1, inputHint));
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" }
            });

            // Act
            var result = Invoke(input, output, null);

            // Assert: same as 2-arg — record_intenthint copied from input to output
            var resultObj = JObject.Parse(result);
            var recordHint = resultObj["steps"][0]["record_intenthint"].Value<string>();
            recordHint.Should().Contain("button.x");
        }

        /// <summary>
        /// Plan-A: when BOTH input AND fallback have empty record_intenthint,
        /// the method should not crash and should leave output unchanged
        /// (no recorder fields to restore).
        /// </summary>
        [Test]
        public void PlanA_BothInputAndFallbackEmpty_NoCrashNoChange()
        {
            // Arrange
            var input = BuildStepsJson(BuildStepWithEmptyRecordIntentHint(1));
            // Fallback also has empty record_intenthint (edge case)
            var fallback = BuildStepsJson(BuildStepWithEmptyRecordIntentHint(1));
            var output = BuildStepsJson(new JObject
            {
                ["step_no"] = 1,
                ["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" }
            });

            // Act
            var result = Invoke(input, output, fallback);

            // Assert: no crash, output is valid JSON
            var resultObj = JObject.Parse(result);
            resultObj["steps"][0]["step_no"].Value<int>().Should().Be(1);
            // No record_intenthint was added (nothing to restore)
            var recordHint = resultObj["steps"][0]["record_intenthint"];
            // record_intenthint may or may not be present (depends on impl), but
            // if present, it should not have content from the empty fallback.
            if (recordHint != null && recordHint.Type == JTokenType.String)
            {
                recordHint.Value<string>().Should().BeNullOrWhiteSpace();
            }
        }

        /// <summary>
        /// Plan-A: multi-step scenario — step 1 has healthy record_intenthint,
        /// step 2 has empty (stripped) record_intenthint. Fallback provides
        /// recovery only for step 2.
        /// </summary>
        [Test]
        public void PlanA_MultiStep_PerStepFallbackRecovery()
        {
            // Arrange: step 1 healthy, step 2 stripped
            var step1Hint = "{\"action\":\"click\",\"recorded_locator\":{\"css_selector\":\"button.step1\"}}";
            var step1 = BuildStepWithStringRecordIntentHint(1, step1Hint);
            var step2 = BuildStepWithEmptyRecordIntentHint(2);
            var input = BuildStepsJson(step1, step2);

            // Fallback: step 1 has different data (should NOT override input),
            // step 2 has the original data (SHOULD be used to recover)
            var fbStep1 = BuildStepWithStringRecordIntentHint(1,
                "{\"action\":\"click\",\"recorded_locator\":{\"css_selector\":\"button.fb1\"}}");
            var fbStep2Hint = "{\"action\":\"toggle\",\"target_type\":\"switch\","
                + "\"container_anchor\":{\"heading\":\"Step2 Card\"}}";
            var fbStep2 = BuildStepWithStringRecordIntentHint(2, fbStep2Hint);
            var fallback = BuildStepsJson(fbStep1, fbStep2);

            var output = BuildStepsJson(
                new JObject
                {
                    ["step_no"] = 1,
                    ["intent_hint"] = new JObject { ["action"] = "click", ["target_type"] = "button" }
                },
                new JObject
                {
                    ["step_no"] = 2,
                    ["intent_hint"] = new JObject { ["action"] = "toggle", ["target_type"] = "switch" }
                });

            // Act
            var result = Invoke(input, output, fallback);

            // Assert
            var resultObj = JObject.Parse(result);

            // Step 1: should use INPUT's data (not fallback)
            var s1Hint = resultObj["steps"][0]["record_intenthint"].Value<string>();
            s1Hint.Should().Contain("button.step1", "step 1 input is authoritative");
            s1Hint.Should().NotContain("button.fb1", "step 1 fallback must not override");

            // Step 2: should be RECOVERED from fallback
            var s2Hint = resultObj["steps"][1]["record_intenthint"];
            s2Hint.Should().NotBeNull("step 2 record_intenthint must be recovered from fallback");
            var s2HintStr = s2Hint.Value<string>();
            s2HintStr.Should().Contain("Step2 Card", "step 2 fallback heading must be restored");
            s2HintStr.Should().Contain("container_anchor");

            // Step 2 intent_hint should have container_anchor re-injected
            var s2Intent = resultObj["steps"][1]["intent_hint"];
            var s2Anchor = s2Intent["container_anchor"];
            s2Anchor.Should().NotBeNull("step 2 container_anchor must be re-injected");
            s2Anchor["heading"].Value<string>().Should().Be("Step2 Card");
        }
    }
}
