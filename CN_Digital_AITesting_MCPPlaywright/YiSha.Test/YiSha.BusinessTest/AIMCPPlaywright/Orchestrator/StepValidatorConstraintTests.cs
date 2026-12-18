using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: consistency-e2e-closure v1.3 Phase 6.3
    /// StepValidator.ValidateAgainstConstraint unit tests.
    ///
    /// Required scenarios (spec v1.3 Phase 6.3):
    ///   (a) step fields match constraint → Pass
    ///   (b) step fields violate constraint → Fail + reason contains field name
    ///   (c) constraint_registry.json missing → Skip (non-blocking)
    ///
    /// Test strategy:
    ///   - Use unique project slug per test (e.g., "test_match_<guid>") to avoid
    ///     cache collision with other tests (the static _constraintCache).
    ///   - Set HARNESS_SCRIPTS_DIR env var to a temp dir per test, create
    ///     constraint_registry.json + operation_registry.json in
    ///     {tmpDir}/output/{project}/.
    ///   - Restore env var + cleanup temp dir in TearDown.
    /// </summary>
    [TestFixture]
    public class StepValidatorConstraintTests
    {
        private string _prevHarnessScriptsDir;
        private string _tmpRoot;

        [SetUp]
        public void SetUp()
        {
            _prevHarnessScriptsDir = Environment.GetEnvironmentVariable("HARNESS_SCRIPTS_DIR");
            _tmpRoot = Path.Combine(Path.GetTempPath(), "stepvalidator_tests_" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(_tmpRoot);
            Environment.SetEnvironmentVariable("HARNESS_SCRIPTS_DIR", _tmpRoot);
        }

        [TearDown]
        public void TearDown()
        {
            Environment.SetEnvironmentVariable("HARNESS_SCRIPTS_DIR", _prevHarnessScriptsDir);
            try
            {
                if (Directory.Exists(_tmpRoot))
                {
                    Directory.Delete(_tmpRoot, recursive: true);
                }
            }
            catch
            {
                // Ignore cleanup errors.
            }
        }

        /// <summary>
        /// Helper: write operation_registry.json + constraint_registry.json
        /// for a given project slug under the current _tmpRoot.
        /// </summary>
        private void WriteRegistries(
            string projectSlug,
            string operationRegistryJson,
            string constraintRegistryJson)
        {
            string outputDir = Path.Combine(_tmpRoot, "output", projectSlug);
            Directory.CreateDirectory(outputDir);
            File.WriteAllText(
                Path.Combine(outputDir, "operation_registry.json"),
                operationRegistryJson);
            File.WriteAllText(
                Path.Combine(outputDir, "constraint_registry.json"),
                constraintRegistryJson);
        }

        /// <summary>
        /// Build a minimal operation_registry.json array with one entry.
        /// </summary>
        private static string BuildOperationRegistryJson(
            string operationId, string action, string elementType)
        {
            var arr = new JArray
            {
                new JObject
                {
                    ["operation_id"] = operationId,
                    ["element_id"] = "elem_test",
                    ["action"] = action,
                    ["element_type"] = elementType
                }
            };
            return arr.ToString(Formatting.None);
        }

        /// <summary>
        /// Build a minimal constraint_registry.json array with one entry
        /// and given postconditions (legacy bare-array format).
        /// </summary>
        private static string BuildConstraintRegistryJson(
            string operationId, JArray postconditions)
        {
            var arr = new JArray
            {
                new JObject
                {
                    ["operation_id"] = operationId,
                    ["preconditions"] = new JObject(),
                    ["postconditions"] = postconditions,
                    ["state_deps"] = new JArray()
                }
            };
            return arr.ToString(Formatting.None);
        }

        /// <summary>
        /// Spec: intent-hint-dna-reference-mandate Phase 4
        /// Build constraint_registry.json in object format
        /// {"target_type_whitelist": [...], "constraints": [...]}.
        /// When targetTypeWhitelist is null, the field is omitted (simulates
        /// a producer that doesn't emit the whitelist).
        /// </summary>
        private static string BuildConstraintRegistryJsonObject(
            string operationId, JArray postconditions, JArray targetTypeWhitelist = null)
        {
            var constraintsArr = new JArray
            {
                new JObject
                {
                    ["operation_id"] = operationId,
                    ["preconditions"] = new JObject(),
                    ["postconditions"] = postconditions,
                    ["state_deps"] = new JArray()
                }
            };
            var obj = new JObject { ["constraints"] = constraintsArr };
            if (targetTypeWhitelist != null)
            {
                obj["target_type_whitelist"] = targetTypeWhitelist;
            }
            return obj.ToString(Formatting.None);
        }

        /// <summary>
        /// Build a TestStep with IntentHint JSON containing the given fields.
        /// IntentHint is stored as JSON string on TestStep.IntentHint.
        /// </summary>
        private static TestStep BuildStep(
            int stepNo,
            string action,
            string targetType,
            bool? waitNavigation = null,
            JObject assertion = null,
            bool? expected = null)
        {
            var hintJo = new JObject
            {
                ["action"] = action,
                ["target_type"] = targetType
            };
            if (waitNavigation.HasValue)
                hintJo["wait_navigation"] = waitNavigation.Value;
            if (assertion != null)
                hintJo["assertion"] = assertion;
            if (expected.HasValue)
                hintJo["expected"] = expected.Value;

            return new TestStep
            {
                StepNo = stepNo,
                Action = $"{action} {targetType}",
                IntentHint = hintJo.ToString(Formatting.None)
            };
        }

        // ============================================================
        // Spec v1.3 Phase 6.3 required scenarios
        // ============================================================

        /// <summary>
        /// Scenario (a): step fields match constraint → Pass.
        /// Setup: postcondition kind=state_change, step has WaitNavigation=true.
        /// Expect: ValidationResult.Pass (IsValid=true, IsSkipped=false).
        /// </summary>
        [Test]
        public void ValidateAgainstConstraint_StepMatchesConstraint_ReturnsPass()
        {
            // Arrange
            string project = "test_match_" + Guid.NewGuid().ToString("N");
            string opId = "abc123def456";
            var postconditions = new JArray
            {
                new JObject
                {
                    ["kind"] = "state_change",
                    ["description"] = "field_has_value"
                }
            };
            WriteRegistries(
                project,
                BuildOperationRegistryJson(opId, "fill", "form_field"),
                BuildConstraintRegistryJson(opId, postconditions));

            var validator = new StepValidator();
            var step = BuildStep(
                stepNo: 1,
                action: "fill",
                targetType: "form_field",
                waitNavigation: true);  // state_change signal

            // Act
            var result = validator.ValidateAgainstConstraint(step, project);

            // Assert
            result.IsValid.Should().BeTrue("matching step should pass");
            result.IsSkipped.Should().BeFalse("validation ran and produced a verdict");
        }

        /// <summary>
        /// Scenario (b): step fields violate constraint → Fail + reason
        /// contains the specific field name (WaitNavigation / Assertion).
        /// Setup: postcondition kind=state_change, step has neither
        /// WaitNavigation=true nor Assertion.type=state_changed.
        /// Expect: ValidationResult.Fail with reason mentioning the field.
        /// </summary>
        [Test]
        public void ValidateAgainstConstraint_StepViolatesConstraint_ReturnsFailWithFieldName()
        {
            // Arrange
            string project = "test_violate_" + Guid.NewGuid().ToString("N");
            string opId = "xyz789abc012";
            var postconditions = new JArray
            {
                new JObject
                {
                    ["kind"] = "state_change",
                    ["description"] = "modal_closed"
                }
            };
            WriteRegistries(
                project,
                BuildOperationRegistryJson(opId, "click", "button"),
                BuildConstraintRegistryJson(opId, postconditions));

            var validator = new StepValidator();
            // Step has NO WaitNavigation, NO Assertion → violates state_change postcondition
            var step = BuildStep(
                stepNo: 2,
                action: "click",
                targetType: "button");

            // Act
            var result = validator.ValidateAgainstConstraint(step, project);

            // Assert
            result.IsValid.Should().BeFalse("violation should produce Fail");
            result.IsSkipped.Should().BeFalse("validation ran and produced a verdict");
            result.Reason.Should().NotBeNullOrEmpty("fail reason must explain the violation");
            // Reason must mention a specific field name (WaitNavigation or Assertion)
            // so the producer (harness) knows what to fix.
            result.Reason.Should().Contain("WaitNavigation",
                "reason must name the field that violates the constraint");
        }

        /// <summary>
        /// Scenario (c): constraint_registry.json missing → Skip (non-blocking).
        /// Setup: no registries written for this project slug.
        /// Expect: ValidationResult.Skip (IsValid=true because not failed,
        /// IsSkipped=true because validation was skipped).
        /// </summary>
        [Test]
        public void ValidateAgainstConstraint_RegistryMissing_ReturnsSkipNonBlocking()
        {
            // Arrange
            string project = "test_missing_" + Guid.NewGuid().ToString("N");
            // Intentionally do NOT call WriteRegistries — files are absent.

            var validator = new StepValidator();
            var step = BuildStep(
                stepNo: 3,
                action: "click",
                targetType: "button");

            // Act
            var result = validator.ValidateAgainstConstraint(step, project);

            // Assert
            result.IsSkipped.Should().BeTrue(
                "missing registry files must not block execution");
            result.IsValid.Should().BeTrue(
                "skipped validation = step is still allowed to execute");
            result.Reason.Should().NotBeNullOrEmpty(
                "skip reason must explain why validation was skipped");
        }

        // ============================================================
        // Additional edge-case coverage (defensive)
        // ============================================================

        /// <summary>
        /// Step with no IntentHint → Skip (can't validate without action).
        /// </summary>
        [Test]
        public void ValidateAgainstConstraint_NullHint_ReturnsSkip()
        {
            var validator = new StepValidator();
            var step = new TestStep
            {
                StepNo = 4,
                Action = "unknown",
                IntentHint = ""  // empty → ParsedIntentHint returns null
            };

            var result = validator.ValidateAgainstConstraint(step, "any_project");

            result.IsSkipped.Should().BeTrue();
            result.IsValid.Should().BeTrue();
        }

        /// <summary>
        /// Step matches via action-only fallback when (action, target_type)
        /// not in registry but action matches another entry.
        /// </summary>
        [Test]
        public void ValidateAgainstConstraint_ActionOnlyFallback_ReturnsPass()
        {
            // Arrange
            string project = "test_fallback_" + Guid.NewGuid().ToString("N");
            string opId = "fallback12345";
            var postconditions = new JArray
            {
                new JObject
                {
                    ["kind"] = "state_change",
                    ["description"] = "form_saved"
                }
            };
            WriteRegistries(
                project,
                BuildOperationRegistryJson(opId, "click", "submit_button"),
                BuildConstraintRegistryJson(opId, postconditions));

            var validator = new StepValidator();
            // Step has target_type="button" but registry has "submit_button"
            // → exact match fails, action-only fallback finds "click"
            var step = BuildStep(
                stepNo: 5,
                action: "click",
                targetType: "button",
                waitNavigation: true);  // satisfies state_change postcondition

            var result = validator.ValidateAgainstConstraint(step, project);
            result.IsValid.Should().BeTrue();
        }

        /// <summary>
        /// Step with no matching action in registry → Skip (non-blocking).
        /// Spec v1.3 Phase 6.3 case b: "No matching operation for (action,
        /// target_type) — the combo is not in the harness operation matrix".
        /// </summary>
        [Test]
        public void ValidateAgainstConstraint_NoMatchingAction_ReturnsSkip()
        {
            // Arrange
            string project = "test_nomatch_" + Guid.NewGuid().ToString("N");
            string opId = "nomatch00001";
            // postconditions present but not relevant (no match found first)
            var postconditions = new JArray
            {
                new JObject { ["kind"] = "state_change" }
            };
            WriteRegistries(
                project,
                BuildOperationRegistryJson(opId, "fill", "form_field"),
                BuildConstraintRegistryJson(opId, postconditions));

            var validator = new StepValidator();
            // Step action="scroll" but registry only has "fill"
            var step = BuildStep(
                stepNo: 6,
                action: "scroll",
                targetType: "body");

            var result = validator.ValidateAgainstConstraint(step, project);
            result.IsSkipped.Should().BeTrue("no matching action must skip, not fail");
        }

        // ============================================================
        // Spec: intent-hint-dna-reference-mandate Phase 4
        // target.type whitelist scenarios
        // ============================================================

        /// <summary>
        /// Spec: intent-hint-dna-reference-mandate Phase 4
        /// Scenario: target.type NOT in whitelist (e.g. table_column) → Fail
        /// with reason containing "unsupported_target_type" and the type name.
        ///
        /// Closes the batch run #4 "Unsupported target type for click:
        /// table_column" failure class — producer (harness) emits a
        /// target.type the executor cannot route, so StepValidator fails
        /// fast at validation time rather than letting the executor time out.
        /// </summary>
        [Test]
        public void ValidateAgainstConstraint_UnsupportedTargetType_ReturnsFail()
        {
            // Arrange
            string project = "test_unsupported_ttype_" + Guid.NewGuid().ToString("N");
            string opId = "unsupported01";
            var postconditions = new JArray
            {
                new JObject { ["kind"] = "state_change", ["description"] = "test" }
            };
            var whitelist = new JArray
            {
                "button", "input", "cell", "menu_item", "text", "search_input"
            };
            WriteRegistries(
                project,
                BuildOperationRegistryJson(opId, "click", "button"),
                BuildConstraintRegistryJsonObject(opId, postconditions, whitelist));

            var validator = new StepValidator();
            // table_column is NOT in whitelist → must Fail
            var step = BuildStep(
                stepNo: 10,
                action: "click",
                targetType: "table_column");

            // Act
            var result = validator.ValidateAgainstConstraint(step, project);

            // Assert
            result.IsValid.Should().BeFalse(
                "unsupported target.type must fail (constraint_violation)");
            result.IsSkipped.Should().BeFalse(
                "validation produced a verdict, not skip");
            result.Reason.Should().Contain("unsupported_target_type",
                "reason must name the violation category");
            result.Reason.Should().Contain("table_column",
                "reason must name the offending target.type");
        }

        /// <summary>
        /// Spec: intent-hint-dna-reference-mandate Phase 4
        /// Scenario: target.type IN whitelist → step passes whitelist check
        /// and proceeds to postcondition check (not rejected by whitelist).
        /// </summary>
        [Test]
        public void ValidateAgainstConstraint_SupportedTargetType_NotRejectedByWhitelist()
        {
            // Arrange
            string project = "test_supported_ttype_" + Guid.NewGuid().ToString("N");
            string opId = "supported01";
            var postconditions = new JArray
            {
                new JObject { ["kind"] = "state_change", ["description"] = "clicked" }
            };
            var whitelist = new JArray
            {
                "button", "input", "cell", "menu_item", "text", "search_input"
            };
            WriteRegistries(
                project,
                BuildOperationRegistryJson(opId, "click", "button"),
                BuildConstraintRegistryJsonObject(opId, postconditions, whitelist));

            var validator = new StepValidator();
            // button IS in whitelist → must NOT be rejected by whitelist
            var step = BuildStep(
                stepNo: 11,
                action: "click",
                targetType: "button",
                waitNavigation: true);  // satisfies state_change postcondition

            // Act
            var result = validator.ValidateAgainstConstraint(step, project);

            // Assert
            result.Reason.Should().NotContain("unsupported_target_type",
                "button is in whitelist, must not be rejected as unsupported");
            result.IsValid.Should().BeTrue(
                "button is in whitelist AND waitNavigation satisfies state_change");
        }

        /// <summary>
        /// Spec: intent-hint-dna-reference-mandate Phase 4
        /// Scenario: legacy bare-array constraint_registry.json (no
        /// target_type_whitelist field) → whitelist check skipped
        /// (backward compatible), validation proceeds normally to
        /// postcondition check.
        ///
        /// Ensures old constraint_registry.json files (emitted before Phase 4)
        /// remain readable and do NOT cause false "unsupported_target_type"
        /// failures when the whitelist field is absent.
        /// </summary>
        [Test]
        public void ValidateAgainstConstraint_LegacyArrayFormat_SkipsWhitelistCheck()
        {
            // Arrange
            string project = "test_legacy_array_" + Guid.NewGuid().ToString("N");
            string opId = "legacy01";
            var postconditions = new JArray
            {
                new JObject { ["kind"] = "state_change", ["description"] = "clicked" }
            };
            // Use bare-array format (no target_type_whitelist) — legacy
            WriteRegistries(
                project,
                BuildOperationRegistryJson(opId, "click", "button"),
                BuildConstraintRegistryJson(opId, postconditions));  // bare array

            var validator = new StepValidator();
            // table_column would fail if whitelist were checked, but legacy
            // format has no whitelist → check skipped → step proceeds to
            // postcondition check (action-only fallback finds "click" entry,
            // waitNavigation=true satisfies state_change postcondition)
            var step = BuildStep(
                stepNo: 12,
                action: "click",
                targetType: "table_column",
                waitNavigation: true);

            // Act
            var result = validator.ValidateAgainstConstraint(step, project);

            // Assert
            result.Reason.Should().NotContain("unsupported_target_type",
                "legacy bare-array format has no whitelist → check must be skipped");
        }

        /// <summary>
        /// Spec: intent-hint-dna-reference-mandate Phase 4
        /// Scenario: navigate + target.type="menu" → whitelist check SKIPPED
        /// (navigate+menu is a valid combination per IntentHintParser
        /// P-Fix-MenuAliasNormalize, which intentionally preserves
        /// target_type="menu" for navigate routing).
        ///
        /// Without this skip, navigate steps with target_type="menu" would
        /// be falsely rejected (menu is not in the whitelist — it is a
        /// ContextLiteral, not a TargetType).
        /// </summary>
        [Test]
        public void ValidateAgainstConstraint_NavigateWithMenu_SkipsWhitelistCheck()
        {
            // Arrange
            string project = "test_navigate_menu_" + Guid.NewGuid().ToString("N");
            string opId = "navigatemenu01";
            var postconditions = new JArray
            {
                new JObject { ["kind"] = "state_change", ["description"] = "nav" }
            };
            var whitelist = new JArray
            {
                "button", "input", "cell", "menu_item", "text", "search_input"
                // NOTE: "menu" intentionally absent — it's a ContextLiteral
            };
            WriteRegistries(
                project,
                BuildOperationRegistryJson(opId, "navigate", "menu_item"),
                BuildConstraintRegistryJsonObject(opId, postconditions, whitelist));

            var validator = new StepValidator();
            // navigate + target_type="menu" — must NOT be rejected by whitelist
            var step = BuildStep(
                stepNo: 13,
                action: "navigate",
                targetType: "menu",
                waitNavigation: true);

            // Act
            var result = validator.ValidateAgainstConstraint(step, project);

            // Assert
            result.Reason.Should().NotContain("unsupported_target_type",
                "navigate+menu is a valid combination — whitelist check must skip");
        }
    }
}
