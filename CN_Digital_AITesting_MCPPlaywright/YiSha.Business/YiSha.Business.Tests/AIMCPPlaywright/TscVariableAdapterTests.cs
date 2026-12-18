using System;
using System.Collections.Generic;
using System.Text;
using Newtonsoft.Json;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;
using Xunit;

namespace YiSha.Business.Tests.AIMCPPlaywright
{
    /// <summary>
    /// Phase C Task C1 — Unit tests for <see cref="TscVariableAdapter"/>.
    ///
    /// Covers the two Phase B migration contract methods:
    ///   - DecodeAndStripVariables: strips variable fields (parameter, contractType)
    ///     on decode for backward compat with old TSC data.
    ///   - EncodeWithoutVariables: strips variable fields before encoding so new TSC
    ///     data never carries them (they now live in TestCaseVariableEntity).
    ///
    /// Notes on the actual TestCaseSteps model (verified against
    /// YiSha.Model/Result/AIMCPPlaywright/TestCaseRunResult/TestCaseRunResultOutput.cs):
    ///   - Fields: step_no, action, expectation, parameter, mcptool, contractType,
    ///     lockedStepScript, intent_hint.
    ///   - There is NO screenshotUrl field on TestCaseSteps (that field lives on
    ///     RecordedStepItem). Tests therefore assert preservation of the non-variable
    ///     fields that actually exist on TestCaseSteps.
    ///   - There is only ONE contractType property (camelCase, type
    ///     VariableContractTypeEnum?). There is no separate PascalCase ContractType
    ///     property; Test 7 documents this and asserts the single field is stripped
    ///     for both enum variants (In=1, Out=2).
    /// </summary>
    public class TscVariableAdapterTests
    {
        // ---------------------------------------------------------------------
        // Helpers
        // ---------------------------------------------------------------------

        /// <summary>
        /// Build a TSC Base64 string from a list of steps, wrapping them in the
        /// { "steps": [...] } TestStepEntity shape that the adapter expects.
        /// This does NOT strip variable fields — it serializes whatever is on the
        /// steps (used to craft "old" TSC data that still carries variable fields).
        /// </summary>
        private static string BuildBase64Tsc(List<TestCaseSteps> steps)
        {
            var wrapper = new TestStepEntity { steps = steps };
            var json = JsonConvert.SerializeObject(wrapper);
            return Convert.ToBase64String(Encoding.UTF8.GetBytes(json));
        }

        /// <summary>
        /// Decode a TSC Base64 string back to its raw JSON text (for assertions on
        /// the wire format, e.g. that variable fields are absent).
        /// </summary>
        private static string DecodeBase64ToJson(string base64Tsc)
        {
            return Encoding.UTF8.GetString(Convert.FromBase64String(base64Tsc));
        }

        /// <summary>
        /// Deserialize a TSC Base64 string into a TestStepEntity (without stripping)
        /// so tests can inspect the raw decoded shape.
        /// </summary>
        private static TestStepEntity DecodeBase64ToWrapper(string base64Tsc)
        {
            var json = DecodeBase64ToJson(base64Tsc);
            return JsonConvert.DeserializeObject<TestStepEntity>(json);
        }

        private static TestCaseSteps MakeStepWithVariables(
            int stepNo,
            string action,
            string parameter,
            VariableContractTypeEnum? contractType)
        {
            return new TestCaseSteps
            {
                step_no = stepNo,
                action = action,
                expectation = $"expectation for {action}",
                parameter = parameter,
                contractType = contractType,
                mcptool = "mcp-click",
                lockedStepScript = "await page.click('#btn');",
                intent_hint = new { action = "click", target = new { type = "button", label = "Submit" } }
            };
        }

        private static TestCaseSteps MakeCleanStep(int stepNo, string action)
        {
            return new TestCaseSteps
            {
                step_no = stepNo,
                action = action,
                expectation = $"expectation for {action}",
                parameter = null,
                contractType = null
            };
        }

        // ---------------------------------------------------------------------
        // DecodeAndStripVariables
        // ---------------------------------------------------------------------

        [Fact]
        public void DecodeAndStripVariables_OldTscWithVariableFields_FieldsStripped()
        {
            // Arrange: "old" TSC whose steps carry variable contract fields.
            var steps = new List<TestCaseSteps>
            {
                MakeStepWithVariables(1, "Enter username", "username", VariableContractTypeEnum.In)
            };
            var base64Tsc = BuildBase64Tsc(steps);

            // Act
            var result = TscVariableAdapter.DecodeAndStripVariables(base64Tsc);

            // Assert
            Assert.NotNull(result);
            Assert.Single(result);
            Assert.Null(result[0].parameter);
            Assert.Null(result[0].contractType);
        }

        [Fact]
        public void DecodeAndStripVariables_NewTscWithoutVariableFields_NoError()
        {
            // Arrange: "new" TSC whose steps never carried variable fields.
            var steps = new List<TestCaseSteps>
            {
                MakeCleanStep(1, "Open page"),
                MakeCleanStep(2, "Click submit")
            };
            var base64Tsc = BuildBase64Tsc(steps);

            // Act
            var result = TscVariableAdapter.DecodeAndStripVariables(base64Tsc);

            // Assert — no exception thrown, steps decoded with correct count.
            Assert.NotNull(result);
            Assert.Equal(2, result.Count);
            Assert.All(result, s => Assert.Null(s.parameter));
            Assert.All(result, s => Assert.Null(s.contractType));
        }

        [Fact]
        public void DecodeAndStripVariables_NullTsc_ReturnsEmptyList()
        {
            // Act
            var result = TscVariableAdapter.DecodeAndStripVariables(null);

            // Assert — returns an empty list, never null, never throws.
            Assert.NotNull(result);
            Assert.Empty(result);
        }

        [Fact]
        public void DecodeAndStripVariables_EmptyTsc_ReturnsEmptyList()
        {
            // Act
            var result = TscVariableAdapter.DecodeAndStripVariables(string.Empty);

            // Assert
            Assert.NotNull(result);
            Assert.Empty(result);
        }

        [Fact]
        public void DecodeAndStripVariables_MalformedBase64_ReturnsEmptyList()
        {
            // Arrange: a string that is not valid Base64.
            var malformed = "not-valid-base64!!!";

            // Act — must not throw; adapter swallows and returns empty list.
            var result = TscVariableAdapter.DecodeAndStripVariables(malformed);

            // Assert
            Assert.NotNull(result);
            Assert.Empty(result);
        }

        [Fact]
        public void DecodeAndStripVariables_PreservesNonVariableFields()
        {
            // Arrange: a step whose non-variable fields must survive decode intact.
            // NOTE: TestCaseSteps has no screenshotUrl field (that lives on
            // RecordedStepItem), so we assert preservation of the non-variable
            // fields that actually exist on the model.
            var step = new TestCaseSteps
            {
                step_no = 1,
                action = "Click button",
                expectation = "Button is clicked",
                mcptool = "mcp-click",
                lockedStepScript = "await page.click('#btn');",
                intent_hint = new { action = "click", target = new { type = "button" } },
                parameter = null,
                contractType = null
            };
            var base64Tsc = BuildBase64Tsc(new List<TestCaseSteps> { step });

            // Act
            var result = TscVariableAdapter.DecodeAndStripVariables(base64Tsc);

            // Assert
            Assert.NotNull(result);
            Assert.Single(result);
            var decoded = result[0];
            Assert.Equal(1, decoded.step_no);
            Assert.Equal("Click button", decoded.action);
            Assert.Equal("Button is clicked", decoded.expectation);
            Assert.Equal("mcp-click", decoded.mcptool);
            Assert.Equal("await page.click('#btn');", decoded.lockedStepScript);
            Assert.NotNull(decoded.intent_hint);
        }

        [Fact]
        public void DecodeAndStripVariables_StripsBothContractTypeVariants()
        {
            // NOTE on the actual model: TestCaseSteps exposes a SINGLE contractType
            // property (camelCase, type VariableContractTypeEnum?). There is no
            // separate PascalCase ContractType property, so there is only one
            // field to strip. This test verifies it is stripped for BOTH enum
            // variants (In=1 and Out=2) when present in old TSC data.
            var steps = new List<TestCaseSteps>
            {
                MakeStepWithVariables(1, "Read input var", "inVar", VariableContractTypeEnum.In),
                MakeStepWithVariables(2, "Write output var", "outVar", VariableContractTypeEnum.Out)
            };
            var base64Tsc = BuildBase64Tsc(steps);

            // Act
            var result = TscVariableAdapter.DecodeAndStripVariables(base64Tsc);

            // Assert — both variants stripped regardless of the enum value.
            Assert.NotNull(result);
            Assert.Equal(2, result.Count);
            Assert.All(result, s => Assert.Null(s.contractType));
            Assert.All(result, s => Assert.Null(s.parameter));
        }

        // ---------------------------------------------------------------------
        // EncodeWithoutVariables
        // ---------------------------------------------------------------------

        [Fact]
        public void EncodeWithoutVariables_OutputHasNoVariableFields()
        {
            // Arrange: steps that carry variable fields going into encode.
            var steps = new List<TestCaseSteps>
            {
                MakeStepWithVariables(1, "Enter value", "test", VariableContractTypeEnum.In)
            };

            // Act
            var base64 = TscVariableAdapter.EncodeWithoutVariables(steps);

            // Assert — decode the produced TSC and confirm variable fields are gone.
            Assert.NotNull(base64);
            var wrapper = DecodeBase64ToWrapper(base64);
            Assert.NotNull(wrapper?.steps);
            Assert.Single(wrapper.steps);
            Assert.Null(wrapper.steps[0].parameter);
            Assert.Null(wrapper.steps[0].contractType);

            // Also assert the wire JSON omits the variable keys entirely (because
            // parameter/contractType carry NullValueHandling.Ignore).
            var json = DecodeBase64ToJson(base64);
            Assert.DoesNotContain("\"parameter\"", json);
            Assert.DoesNotContain("\"contractType\"", json);
        }

        [Fact]
        public void EncodeWithoutVariables_RoundTripStable()
        {
            // Idempotency: encode -> decode -> encode -> decode must yield identical
            // results. After the first encode the data is "clean" (no variable
            // fields), so subsequent encode/decode cycles must not drift.
            var steps1 = new List<TestCaseSteps>
            {
                MakeStepWithVariables(1, "Enter value", "v1", VariableContractTypeEnum.In),
                MakeStepWithVariables(2, "Read value", "v2", VariableContractTypeEnum.Out)
            };

            // First cycle.
            var base64A = TscVariableAdapter.EncodeWithoutVariables(steps1);
            var stepsA = TscVariableAdapter.DecodeAndStripVariables(base64A);

            // Second cycle (re-encode the already-clean decoded steps).
            var base64B = TscVariableAdapter.EncodeWithoutVariables(stepsA);
            var stepsB = TscVariableAdapter.DecodeAndStripVariables(base64B);

            // Assert — the two Base64 payloads are byte-identical (stable round trip)
            // and the decoded step lists match field-by-field.
            Assert.Equal(base64A, base64B);
            Assert.Equal(stepsA.Count, stepsB.Count);
            for (int i = 0; i < stepsA.Count; i++)
            {
                Assert.Equal(stepsA[i].step_no, stepsB[i].step_no);
                Assert.Equal(stepsA[i].action, stepsB[i].action);
                Assert.Equal(stepsA[i].expectation, stepsB[i].expectation);
                Assert.Null(stepsB[i].parameter);
                Assert.Null(stepsB[i].contractType);
            }
        }

        [Fact]
        public void EncodeWithoutVariables_EmptySteps_ValidEmptyTsc()
        {
            // Arrange
            var steps = new List<TestCaseSteps>();

            // Act
            var base64 = TscVariableAdapter.EncodeWithoutVariables(steps);

            // Assert — output is valid Base64 that decodes to { "steps": [] }.
            Assert.NotNull(base64);
            var json = DecodeBase64ToJson(base64);
            Assert.Equal("{\"steps\":[]}", json);

            var wrapper = DecodeBase64ToWrapper(base64);
            Assert.NotNull(wrapper?.steps);
            Assert.Empty(wrapper.steps);
        }
    }
}
