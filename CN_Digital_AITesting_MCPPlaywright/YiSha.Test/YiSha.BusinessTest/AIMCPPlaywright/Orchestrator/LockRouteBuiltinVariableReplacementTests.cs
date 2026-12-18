using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright.VariableReplacement;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Unit tests for P-Fix-LockRouteBuiltinVar fix.
    ///
    /// Regression evidence (runGuid=28d5e1b7, 2026-07-20 08:25):
    ///   - Step6 Action="Fill  {random} into the 'Max Transaction' input field"
    ///   - LockRoute mode only replaced variables inside locked scripts (via LockVariableReplacementService)
    ///   - step.Action text for non-locked steps (LLM-routed) was NOT processed by UnifiedExecutionVariableReplacer
    ///   - LLM extracted intent with value="{random}" → MCP tried to fill literal "{random}" → step failed
    ///   - AIRoute mode worked because it called UnifiedExecutionVariableReplacer.ReplaceAll on the full JSON
    ///
    /// Fix: Added UnifiedExecutionVariableReplacer.ReplaceAll to LockRoute branch in
    ///      OrchestratorPhaseExecutor.ReplaceVariablesAsync (after PopulateLockedStepScriptsAsync).
    ///
    /// These tests verify the core behavior: UnifiedExecutionVariableReplacer.ReplaceAll correctly
    /// replaces builtin variables ({random}, {timestamp}, {guid}, etc.) in step.Action text
    /// embedded within a steps JSON structure.
    /// </summary>
    [TestFixture]
    public class LockRouteBuiltinVariableReplacementTests
    {
        private UnifiedExecutionVariableReplacer _replacer;
        private BuiltinVariableManager _builtinManager;

        [SetUp]
        public void SetUp()
        {
            _builtinManager = BuiltinVariableManager.Instance;
            _replacer = new UnifiedExecutionVariableReplacer(_builtinManager);
        }

        /// <summary>
        /// Reproduces the exact Step6 failure scenario:
        /// step.Action = "Fill  {random} into the 'Max Transaction' input field"
        /// After ReplaceAll, {random} should be replaced with a numeric string.
        /// </summary>
        [Test]
        public void ReplaceAll_Step6RandomPlaceholder_ReplacesWithNumericValue()
        {
            // Arrange — exact step.Action from runGuid=28d5e1b7 Step6
            string stepAction = "Fill  {random} into the 'Max Transaction' input field";

            // Act — replace with empty variables (builtin-only fallback path)
            string result = _replacer.ReplaceAll(stepAction, new List<TestCaseVariableEntity>(), null);

            // Assert — {random} replaced, result should not contain literal "{random}"
            result.Should().NotContain("{random}");
            result.Should().StartWith("Fill  ");
            result.Should().Contain("into the 'Max Transaction' input field");
            // Extract the replaced value and verify it's numeric
            string replacedValue = result
                .Replace("Fill  ", "")
                .Replace(" into the 'Max Transaction' input field", "");
            int.Parse(replacedValue).Should().BeGreaterOrEqualTo(0);
        }

        /// <summary>
        /// Reproduces the full steps JSON structure that LockRoute processes.
        /// The testStepComplete JSON contains a steps array with step.Action fields
        /// that may contain {random} placeholders.
        /// </summary>
        [Test]
        public void ReplaceAll_StepsJsonWithRandomInAction_ReplacesAllOccurrences()
        {
            // Arrange — simplified steps JSON matching the real TestStepComplete structure
            var stepsJson = new
            {
                steps = new[]
                {
                    new { step_no = 1, action = "Click the 'Admin' button" },
                    new { step_no = 6, action = "Fill  {random} into the 'Max Transaction' input field" },
                    new { step_no = 7, action = "Click the 'Create' button" }
                }
            };
            string json = JsonConvert.SerializeObject(stepsJson);

            // Act
            string result = _replacer.ReplaceAll(json, new List<TestCaseVariableEntity>(), null);

            // Assert — parse result and verify step 6 action no longer contains {random}
            var parsed = JObject.Parse(result);
            var steps = parsed["steps"] as JArray;
            steps.Should().NotBeNull();
            steps.Count.Should().Be(3);

            var step6Action = steps[1]["action"].Value<string>();
            step6Action.Should().NotContain("{random}");
            step6Action.Should().StartWith("Fill  ");
            step6Action.Should().Contain("into the 'Max Transaction' input field");

            // Step 1 and 7 should be unchanged (no placeholders)
            steps[0]["action"].Value<string>().Should().Be("Click the 'Admin' button");
            steps[2]["action"].Value<string>().Should().Be("Click the 'Create' button");
        }

        /// <summary>
        /// Verifies that multiple builtin variables in the same step.Action are all replaced.
        /// </summary>
        [Test]
        public void ReplaceAll_MultipleBuiltinVariables_ReplacesAll()
        {
            // Arrange
            string action = "Fill {random} and {timestamp} into the form, guid={guid}";

            // Act
            string result = _replacer.ReplaceAll(action, new List<TestCaseVariableEntity>(), null);

            // Assert
            result.Should().NotContain("{random}");
            result.Should().NotContain("{timestamp}");
            result.Should().NotContain("{guid}");
            result.Should().Contain("and");
            result.Should().Contain("into the form");
        }

        /// <summary>
        /// Verifies that null variables list triggers builtin-only replacement
        /// (the fallback path in ReplaceAll when variables is null or empty).
        /// This is the exact code path LockRoute takes when there are no user variables.
        /// </summary>
        [Test]
        public void ReplaceAll_NullVariables_FallsBackToBuiltinOnlyReplacement()
        {
            // Arrange
            string action = "Fill {random} into the input";

            // Act — null variables triggers the builtin-only fallback at L30 of UnifiedExecutionVariableReplacer
            string result = _replacer.ReplaceAll(action, null, null);

            // Assert
            result.Should().NotContain("{random}");
        }

        /// <summary>
        /// Verifies that non-builtin placeholders (like {userVar}) are NOT replaced
        /// when there are no matching user variables.
        /// This ensures we don't accidentally replace non-builtin placeholders.
        /// </summary>
        [Test]
        public void ReplaceAll_NonBuiltinPlaceholderWithoutUserVariable_LeavesPlaceholderIntact()
        {
            // Arrange — {customVar} is not a builtin variable
            string action = "Fill {customVar} into the input, random={random}";

            // Act
            string result = _replacer.ReplaceAll(action, new List<TestCaseVariableEntity>(), null);

            // Assert — {customVar} preserved (not a builtin), {random} replaced
            result.Should().Contain("{customVar}");
            result.Should().NotContain("{random}");
        }

        /// <summary>
        /// Verifies that the replacement is deterministic within the same suite context
        /// (same {random} value used across multiple calls when suite context is set).
        /// This ensures consistency: if Step6 uses {random}, the same value should be
        /// used if Step10 also references {random}.
        /// </summary>
        [Test]
        public void ReplaceAll_SameSuiteContext_ProducesConsistentRandomValue()
        {
            // Arrange — set suite context for caching
            long testSuiteId = 999888777666;
            _builtinManager.SetSuiteContext(testSuiteId);

            try
            {
                string action1 = "Fill {random} into field A";
                string action2 = "Fill {random} into field B";

                // Act — two separate replacements within the same suite context
                string result1 = _replacer.ReplaceAll(action1, new List<TestCaseVariableEntity>(), null);
                string result2 = _replacer.ReplaceAll(action2, new List<TestCaseVariableEntity>(), null);

                // Assert — extract the random values and verify they match (suite caching)
                string value1 = result1.Replace("Fill ", "").Replace(" into field A", "");
                string value2 = result2.Replace("Fill ", "").Replace(" into field B", "");
                value1.Should().Be(value2, "same suite context should produce same {random} value");
            }
            finally
            {
                _builtinManager.ClearSuiteContext();
            }
        }

        /// <summary>
        /// Regression test simulating the exact runGuid=28d5e1b7 Step6 scenario:
        /// - step.Action contains {random}
        /// - No user variables (empty list)
        /// - ReplaceAll should produce a valid numeric value that can be typed into an input
        /// </summary>
        [Test]
        public void Regression_28d5e1b7_Step6_RandomPlaceholderReplacedBeforeMcp()
        {
            // Arrange — exact step.Action from the failed run
            string originalAction = "Fill  {random} into the 'Max Transaction' input field";

            // Act — simulate the LockRoute fix: ReplaceAll on the step.Action
            string replacedAction = _replacer.ReplaceAll(originalAction, new List<TestCaseVariableEntity>(), null);

            // Assert — the replaced action should be safe to send to MCP
            replacedAction.Should().NotContain("{random}", "{random} must be replaced before MCP execution");

            // The replaced value should be a valid integer (0-999999 range per BuiltinVariableManager)
            string replacedValue = replacedAction
                .Replace("Fill  ", "")
                .Replace(" into the 'Max Transaction' input field", "");
            int parsed = int.Parse(replacedValue);
            parsed.Should().BeInRange(0, 999999);

            // Verify the action structure is preserved
            replacedAction.Should().StartWith("Fill  ");
            replacedAction.Should().EndWith("into the 'Max Transaction' input field");
        }
    }
}
