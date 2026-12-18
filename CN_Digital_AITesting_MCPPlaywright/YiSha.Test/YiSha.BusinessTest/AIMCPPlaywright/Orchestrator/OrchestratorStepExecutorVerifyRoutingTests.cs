using System;
using System.Linq;
using FluentAssertions;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P3 (v6 Spec) Unit tests: Verify Path via Schema — C# side.
    ///
    /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P3 (L264-291).
    ///
    /// Covers the C# side of P3:
    ///   1. IsIntentHintVerifyAction routing trigger
    ///      (OrchestratorStepExecutor.cs L223-229)
    ///      - returns true when IntentHint.action == "verify" (case-insensitive)
    ///      - returns false when action is non-verify (click/fill/etc.)
    ///      - returns false when step is null or IntentHint is empty/invalid JSON
    ///   2. IntentHintSchema.AllowedAssertionTypes includes the new composite aliases
    ///      text_equals and value_contains (mirror of Python AssertionTypeLiteral).
    ///   3. IntentHintValidator.Validate accepts IntentHint JSON containing
    ///      assertion.type = text_equals / value_contains (schema-level acceptance).
    ///
    /// Together with the Python tests/test_verify_assertion_p3.py, this closes the
    /// P3 spec verification loop on both sides of the wire.
    ///
    /// Test categories:
    ///   A  IsIntentHintVerifyAction_Positive — action=verify triggers routing
    ///   B  IsIntentHintVerifyAction_Negative — non-verify actions do not trigger
    ///   C  IsIntentHintVerifyAction_NullSafe — null step / empty IntentHint / bad JSON
    ///   D  Schema_AllowedAssertionTypes — text_equals / value_contains included
    ///   E  Validator_AcceptsAliases — schema validation passes for alias assertions
    ///   F  Validator_RejectsUnknown — regression: unknown assertion type still fails
    /// </summary>
    [TestFixture]
    public class OrchestratorStepExecutorVerifyRoutingTests
    {
        // ─────────────────────────────────────────────────────────────────────
        // A. IsIntentHintVerifyAction — positive cases (action == "verify")
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void A_IsIntentHintVerifyAction_ReturnsTrue_WhenActionIsVerify()
        {
            // Arrange: IntentHint.action == "verify" — schema-driven trigger
            // for VerifyEngine routing (P3-Fix4).
            var step = new TestStep
            {
                StepNo = 1,
                Action = "Verify the Submit button is visible",
                IntentHint = "{\"action\":\"verify\"}"
            };

            // Act
            bool result = OrchestratorStepExecutor.IsIntentHintVerifyAction(step);

            // Assert
            result.Should().BeTrue(
                "IntentHint.action == \"verify\" must trigger VerifyEngine routing (P3-Fix4)"
            );
        }

        [Test]
        public void A_IsIntentHintVerifyAction_ReturnsTrue_CaseInsensitive()
        {
            // Arrange: VERIFY (uppercase) — case-insensitive comparison
            // per OrchestratorStepExecutor.cs L228 (StringComparison.OrdinalIgnoreCase).
            var step = new TestStep
            {
                StepNo = 1,
                Action = "Verify status",
                IntentHint = "{\"action\":\"VERIFY\"}"
            };

            bool result = OrchestratorStepExecutor.IsIntentHintVerifyAction(step);

            result.Should().BeTrue(
                "case-insensitive comparison: VERIFY == verify (OrdinalIgnoreCase)"
            );
        }

        [Test]
        public void A_IsIntentHintVerifyAction_ReturnsTrue_MixedCase()
        {
            var step = new TestStep
            {
                StepNo = 1,
                Action = "Verify",
                IntentHint = "{\"action\":\"VeRiFy\"}"
            };

            bool result = OrchestratorStepExecutor.IsIntentHintVerifyAction(step);

            result.Should().BeTrue("mixed-case action must still match verify");
        }

        // ─────────────────────────────────────────────────────────────────────
        // B. IsIntentHintVerifyAction — negative cases (action != "verify")
        // ─────────────────────────────────────────────────────────────────────

        [TestCase("click")]
        [TestCase("fill")]
        [TestCase("select")]
        [TestCase("navigate")]
        [TestCase("toggle")]
        [TestCase("scroll")]
        [TestCase("upload")]
        [TestCase("wait")]
        [TestCase("keyboard")]
        public void B_IsIntentHintVerifyAction_ReturnsFalse_ForNonVerifyActions(string action)
        {
            // Arrange: every non-verify action must NOT trigger VerifyEngine routing.
            // These should fall through to the regular Phase 2/3/4 pipeline
            // (FastPath / LockedScript / LLM Routing).
            var step = new TestStep
            {
                StepNo = 1,
                Action = $"{action} something",
                IntentHint = $"{{\"action\":\"{action}\"}}"
            };

            bool result = OrchestratorStepExecutor.IsIntentHintVerifyAction(step);

            result.Should().BeFalse(
                $"action={action} must not trigger VerifyEngine (only \"verify\" does)"
            );
        }

        [Test]
        public void B_IsIntentHintVerifyAction_ReturnsFalse_WhenActionMissing()
        {
            // Arrange: IntentHint JSON without action field.
            // IntentHintParser.Parse returns IntentHint with Action=null →
            // string.Equals(null, "verify") == false → returns false.
            var step = new TestStep
            {
                StepNo = 1,
                Action = "Verify something",
                IntentHint = "{\"label\":\"Status\"}"
            };

            bool result = OrchestratorStepExecutor.IsIntentHintVerifyAction(step);

            result.Should().BeFalse(
                "missing action field → Action == null → does not equal \"verify\""
            );
        }

        // ─────────────────────────────────────────────────────────────────────
        // C. IsIntentHintVerifyAction — null-safety (step / IntentHint / bad JSON)
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void C_IsIntentHintVerifyAction_ReturnsFalse_WhenStepIsNull()
        {
            // Arrange: null step — guard clause on L225 returns false early.
            TestStep step = null;

            bool result = OrchestratorStepExecutor.IsIntentHintVerifyAction(step);

            result.Should().BeFalse("null step must short-circuit to false (guard on L225)");
        }

        [Test]
        public void C_IsIntentHintVerifyAction_ReturnsFalse_WhenIntentHintIsEmpty()
        {
            // Arrange: empty IntentHint string.
            // IntentHintParser.Parse returns null on empty (L147) → hint == null → false.
            var step = new TestStep
            {
                StepNo = 1,
                Action = "Verify something",
                IntentHint = ""
            };

            bool result = OrchestratorStepExecutor.IsIntentHintVerifyAction(step);

            result.Should().BeFalse(
                "empty IntentHint → ParsedIntentHint == null → returns false (L226-227)"
            );
        }

        [Test]
        public void C_IsIntentHintVerifyAction_ReturnsFalse_WhenIntentHintIsWhitespace()
        {
            var step = new TestStep
            {
                StepNo = 1,
                Action = "Verify something",
                IntentHint = "   \t\n  "
            };

            bool result = OrchestratorStepExecutor.IsIntentHintVerifyAction(step);

            result.Should().BeFalse(
                "whitespace-only IntentHint → IsNullOrWhiteSpace returns null → false"
            );
        }

        [Test]
        public void C_IsIntentHintVerifyAction_ReturnsFalse_WhenIntentHintIsInvalidJson()
        {
            // Arrange: invalid JSON — IntentHintParser.Parse catches the exception
            // and returns null (L148 try-catch) → hint == null → false.
            // This is critical: a malformed IntentHint must not crash the routing
            // decision; the NL heuristic IsReadOnlyStep still runs as fallback.
            var step = new TestStep
            {
                StepNo = 1,
                Action = "Verify something",
                IntentHint = "not a valid json string"
            };

            bool result = OrchestratorStepExecutor.IsIntentHintVerifyAction(step);

            result.Should().BeFalse(
                "invalid JSON IntentHint → parser returns null → false " +
                "(NL heuristic IsReadOnlyStep still runs as fallback)"
            );
        }

        // ─────────────────────────────────────────────────────────────────────
        // D. IntentHintSchema.AllowedAssertionTypes — alias inclusion
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void D_AllowedAssertionTypes_IncludesTextEqualsAlias()
        {
            // P3-Fix1: text_equals composite alias (text + operator=equals) must
            // be in the C# AllowedAssertionTypes array so the validator accepts
            // it at the schema boundary. This mirrors the Python
            // AssertionTypeLiteral Literal[...] union (intent_models.py L121).
            bool contains = IntentHintSchema.AllowedAssertionTypes.Contains("text_equals");

            contains.Should().BeTrue(
                "text_equals must be in AllowedAssertionTypes so the schema validator " +
                "accepts IntentHint JSON with assertion.type=text_equals"
            );
        }

        [Test]
        public void D_AllowedAssertionTypes_IncludesValueContainsAlias()
        {
            // P3-Fix1: value_contains composite alias (value + operator=contains)
            // must be in the C# AllowedAssertionTypes array.
            bool contains = IntentHintSchema.AllowedAssertionTypes.Contains("value_contains");

            contains.Should().BeTrue(
                "value_contains must be in AllowedAssertionTypes so the schema validator " +
                "accepts IntentHint JSON with assertion.type=value_contains"
            );
        }

        [Test]
        public void D_AllowedAssertionTypes_StillIncludesCanonicalTypes()
        {
            // Regression: adding aliases must not remove existing canonical types.
            // The decomposed forms (text, value) must still be valid.
            var canonicalTypes = new[] { "text", "value", "visible", "state_changed", "row_count" };
            foreach (var t in canonicalTypes)
            {
                IntentHintSchema.AllowedAssertionTypes.Contains(t).Should().BeTrue(
                    $"canonical type {t} must still be present (alias addition must not remove existing)"
                );
            }
        }

        // ─────────────────────────────────────────────────────────────────────
        // E. IntentHintValidator.Validate — accepts alias assertions
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void E_Validator_AcceptsTextEqualsAlias()
        {
            // P3-Fix1: validate IntentHint JSON containing assertion.type=text_equals.
            // The validator must accept this at the schema boundary; downstream
            // normalize_verify_intent (Python) rewrites it to type=text + operator=equals.
            string json = "{\"action\":\"verify\",\"target\":{\"type\":\"text\",\"semantic_locator\":{\"label\":\"Status\"}},\"assertion\":{\"type\":\"text_equals\",\"expected\":\"Active\"}}";

            var result = IntentHintValidator.Validate(json);

            result.IsValid.Should().BeTrue(
                $"text_equals must pass schema validation. Got violations: {result.GetSummary()}"
            );
        }

        [Test]
        public void E_Validator_AcceptsValueContainsAlias()
        {
            // P3-Fix1: validate IntentHint JSON containing assertion.type=value_contains.
            string json = "{\"action\":\"verify\",\"target\":{\"type\":\"input\",\"semantic_locator\":{\"label\":\"Email\"}},\"assertion\":{\"type\":\"value_contains\",\"expected\":\"@example.com\"}}";

            var result = IntentHintValidator.Validate(json);

            result.IsValid.Should().BeTrue(
                $"value_contains must pass schema validation. Got violations: {result.GetSummary()}"
            );
        }

        [Test]
        public void E_Validator_AcceptsCanonicalTextAndValue()
        {
            // Regression: the canonical decomposed forms must still validate.
            string textJson = "{\"action\":\"verify\",\"assertion\":{\"type\":\"text\",\"expected\":\"Active\"}}";
            string valueJson = "{\"action\":\"verify\",\"assertion\":{\"type\":\"value\",\"expected\":\"x\"}}";

            IntentHintValidator.Validate(textJson).IsValid.Should().BeTrue(
                "canonical type=text must still validate"
            );
            IntentHintValidator.Validate(valueJson).IsValid.Should().BeTrue(
                "canonical type=value must still validate"
            );
        }

        // ─────────────────────────────────────────────────────────────────────
        // F. IntentHintValidator.Validate — rejects unknown assertion type
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void F_Validator_RejectsUnknownAssertionType()
        {
            // Regression: an unknown assertion type (typo or future type not yet
            // added to the schema) must still be rejected with TypeInvalidLiteral.
            // This ensures the schema remains the single source of truth — adding
            // a new type requires updating both Python AssertionTypeLiteral AND
            // C# AllowedAssertionTypes (SchemaSync enforced on the Python side).
            string json = "{\"action\":\"verify\",\"assertion\":{\"type\":\"text_equalss\",\"expected\":\"Active\"}}";

            var result = IntentHintValidator.Validate(json);

            result.IsValid.Should().BeFalse(
                "unknown assertion type (typo: text_equalss) must be rejected"
            );
            result.Violations.Should().Contain(v =>
                v.Type == IntentHintValidator.TypeInvalidLiteral &&
                v.Field.Contains("assertion.type"),
                "violation must be on assertion.type with TypeInvalidLiteral"
            );
        }

        [Test]
        public void F_Validator_RejectsCompletelyUnknownType()
        {
            // Sanity: a made-up assertion type must fail validation.
            string json = "{\"action\":\"verify\",\"assertion\":{\"type\":\"this_is_not_a_real_type\"}}";

            var result = IntentHintValidator.Validate(json);

            result.IsValid.Should().BeFalse(
                "completely unknown assertion type must be rejected"
            );
        }
    }
}
