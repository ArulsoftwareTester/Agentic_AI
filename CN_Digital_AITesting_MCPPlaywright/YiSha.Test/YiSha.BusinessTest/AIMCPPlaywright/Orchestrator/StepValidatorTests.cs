using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P4 (Post-Standardization Step Validation) unit tests for StepValidator.
    /// Validates that:
    /// - Navigate steps referencing non-existent pages are marked invalid (deferred)
    /// - Valid steps pass validation unchanged
    /// - Cases with mixed valid/invalid steps continue (invalid removed, valid kept)
    /// </summary>
    [TestFixture]
    public class StepValidatorTests
    {
        /// <summary>
        /// Testable StepValidator that overrides DB-dependent methods to return
        /// canned page names and EAD aliases (avoids real DB queries in tests).
        /// </summary>
        private class TestableStepValidator : StepValidator
        {
            private readonly List<string> _pageNames;
            private readonly HashSet<string> _eadAliases;

            public TestableStepValidator(
                List<string> pageNames = null,
                HashSet<string> eadAliases = null)
            {
                _pageNames = pageNames ?? new List<string>();
                _eadAliases = eadAliases ?? new HashSet<string>();
            }

            protected override Task<List<string>> LoadPageNamesAsync(long projectId)
            {
                return Task.FromResult(_pageNames);
            }

            protected override Task<HashSet<string>> LoadEadAliasesAsync(long projectId)
            {
                return Task.FromResult(_eadAliases);
            }
        }

        /// <summary>
        /// Helper: build a TestStep with the given action and optional intent_hint JSON.
        /// </summary>
        private static TestStep BuildStep(int stepNo, string action,
            string intentHintJson = null)
        {
            return new TestStep
            {
                StepNo = stepNo,
                Action = action,
                Expectation = "",
                IntentHint = intentHintJson ?? ""
            };
        }

        private const string NavigateIntentHint =
            "{\"action\":\"navigate\",\"target_type\":\"page\"}";

        private const string ClickIntentHint =
            "{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Save\"}";

        #region Invalid Navigate Step Tests

        [Test]
        public async Task test_invalid_navigate_step_marked_deferred()
        {
            // Arrange: navigate to a page that doesn't exist in the registry
            var knownPages = new List<string>
            {
                "Test Case Library",
                "Dashboard",
                "User Management"
            };
            var validator = new TestableStepValidator(knownPages);
            var steps = new List<TestStep>
            {
                BuildStep(1, "Navigate to McpTestSuite page", NavigateIntentHint)
            };

            // Act
            var results = await validator.ValidateStepsAsync(steps, projectId: 100);

            // Assert
            results.Should().HaveCount(1);
            results[0].StepNo.Should().Be(1);
            results[0].IsValid.Should().BeFalse(
                "the page 'McpTestSuite' is not in the known page registry");
            results[0].Suggestion.Should().Contain("McpTestSuite");
            results[0].Suggestion.Should().Contain("not found");
            results[0].Suggestion.Should().Contain("Re-record");
        }

        [Test]
        public async Task test_invalid_navigate_step_via_go_to_marked_deferred()
        {
            // Arrange: "Go to" variant should also be detected as navigate
            var knownPages = new List<string> { "Dashboard", "Settings" };
            var validator = new TestableStepValidator(knownPages);
            var steps = new List<TestStep>
            {
                BuildStep(2, "Go to the NonExistentPage page", NavigateIntentHint)
            };

            // Act
            var results = await validator.ValidateStepsAsync(steps, projectId: 100);

            // Assert
            results[0].IsValid.Should().BeFalse();
            results[0].Suggestion.Should().Contain("NonExistentPage");
        }

        [Test]
        public async Task test_invalid_navigate_step_removed_from_json()
        {
            // Arrange: verify RemoveInvalidStepsFromJson removes the right step
            var json = "{\"steps\":[" +
                       "{\"step_no\":1,\"action\":\"Navigate to ValidPage page\"}," +
                       "{\"step_no\":2,\"action\":\"Navigate to BadPage page\"}," +
                       "{\"step_no\":3,\"action\":\"Click 'Save' button\"}" +
                       "]}";
            var invalidStepNos = new HashSet<int> { 2 };

            // Act
            var result = StepValidator.RemoveInvalidStepsFromJson(json, invalidStepNos);

            // Assert: step 2 should be removed, steps 1 and 3 remain
            result.Should().Contain("\"step_no\":1");
            result.Should().NotContain("\"step_no\":2");
            result.Should().Contain("\"step_no\":3");
        }

        #endregion

        #region Valid Steps Tests

        [Test]
        public async Task test_valid_steps_unaffected()
        {
            // Arrange: all steps reference valid pages and elements
            var knownPages = new List<string>
            {
                "Test Case Library",
                "Dashboard",
                "User Management"
            };
            var eadAliases = new HashSet<string> { "Save", "Cancel", "Edit" };
            var validator = new TestableStepValidator(knownPages, eadAliases);
            var steps = new List<TestStep>
            {
                BuildStep(1, "Navigate to Test Case Library page", NavigateIntentHint),
                BuildStep(2, "Click 'Save' button", ClickIntentHint),
                BuildStep(3, "Navigate to Dashboard page", NavigateIntentHint)
            };

            // Act
            var results = await validator.ValidateStepsAsync(steps, projectId: 100);

            // Assert: all steps should be valid
            results.Should().HaveCount(3);
            results.All(r => r.IsValid).Should().BeTrue(
                "all steps reference valid pages and known aliases");
        }

        [Test]
        public async Task test_valid_navigate_partial_match_passes()
        {
            // Arrange: fuzzy matching — "Test Case" is a substring of "Test Case Library"
            var knownPages = new List<string> { "Test Case Library" };
            var validator = new TestableStepValidator(knownPages);
            var steps = new List<TestStep>
            {
                BuildStep(1, "Navigate to Test Case page", NavigateIntentHint)
            };

            // Act
            var results = await validator.ValidateStepsAsync(steps, projectId: 100);

            // Assert: partial match should pass (bidirectional Contains)
            results[0].IsValid.Should().BeTrue(
                "bidirectional Contains should match 'Test Case' as substring of 'Test Case Library'");
        }

        [Test]
        public async Task test_valid_navigate_case_insensitive_passes()
        {
            // Arrange: case-insensitive matching
            var knownPages = new List<string> { "Dashboard" };
            var validator = new TestableStepValidator(knownPages);
            var steps = new List<TestStep>
            {
                BuildStep(1, "Navigate to DASHBOARD page", NavigateIntentHint)
            };

            // Act
            var results = await validator.ValidateStepsAsync(steps, projectId: 100);

            // Assert
            results[0].IsValid.Should().BeTrue();
        }

        [Test]
        public async Task test_non_navigate_step_without_ead_passes()
        {
            // Arrange: click step with empty EAD — should pass (EAD may be empty on first runs)
            var knownPages = new List<string> { "Dashboard" };
            var emptyEad = new HashSet<string>();
            var validator = new TestableStepValidator(knownPages, emptyEad);
            var steps = new List<TestStep>
            {
                BuildStep(1, "Click 'SomeRandomButton' button", ClickIntentHint)
            };

            // Act
            var results = await validator.ValidateStepsAsync(steps, projectId: 100);

            // Assert: should NOT be marked invalid — EAD is empty, soft check only
            results[0].IsValid.Should().BeTrue(
                "EAD validation is soft — empty EAD should not block steps");
        }

        [Test]
        public async Task test_navigate_step_passes_when_page_registry_empty()
        {
            // Arrange: no pages in registry — navigate steps should pass (can't validate)
            var emptyPages = new List<string>();
            var validator = new TestableStepValidator(emptyPages);
            var steps = new List<TestStep>
            {
                BuildStep(1, "Navigate to AnyPage page", NavigateIntentHint)
            };

            // Act
            var results = await validator.ValidateStepsAsync(steps, projectId: 100);

            // Assert: should pass — empty registry means we can't validate
            results[0].IsValid.Should().BeTrue(
                "empty page registry should not block navigate steps");
        }

        #endregion

        #region Mixed Valid/Invalid Tests

        [Test]
        public async Task test_case_continues_after_invalid_step_skipped()
        {
            // Arrange: mix of valid and invalid steps
            var knownPages = new List<string>
            {
                "Test Case Library",
                "Dashboard"
            };
            var validator = new TestableStepValidator(knownPages);
            var steps = new List<TestStep>
            {
                BuildStep(1, "Navigate to Test Case Library page", NavigateIntentHint),
                BuildStep(2, "Navigate to NonExistentPage page", NavigateIntentHint),
                BuildStep(3, "Click 'Save' button", ClickIntentHint),
                BuildStep(4, "Navigate to Dashboard page", NavigateIntentHint)
            };

            // Act
            var results = await validator.ValidateStepsAsync(steps, projectId: 100);

            // Assert: step 2 should be invalid, others valid
            results.Should().HaveCount(4);
            results[0].IsValid.Should().BeTrue("step 1 navigates to a valid page");
            results[1].IsValid.Should().BeFalse("step 2 navigates to a non-existent page");
            results[2].IsValid.Should().BeTrue("step 3 is a click step (no page validation)");
            results[3].IsValid.Should().BeTrue("step 4 navigates to a valid page");

            // Verify that removing invalid steps keeps the valid ones
            var invalidStepNos = results
                .Where(r => !r.IsValid)
                .Select(r => r.StepNo)
                .ToHashSet();
            invalidStepNos.Should().ContainSingle().Which.Should().Be(2);
        }

        [Test]
        public async Task test_case_continues_all_navigate_invalid()
        {
            // Arrange: all navigate steps reference non-existent pages
            var knownPages = new List<string> { "Dashboard" };
            var validator = new TestableStepValidator(knownPages);
            var steps = new List<TestStep>
            {
                BuildStep(1, "Navigate to BadPage1 page", NavigateIntentHint),
                BuildStep(2, "Navigate to BadPage2 page", NavigateIntentHint)
            };

            // Act
            var results = await validator.ValidateStepsAsync(steps, projectId: 100);

            // Assert: both should be invalid
            results.Should().HaveCount(2);
            results.All(r => !r.IsValid).Should().BeTrue();
        }

        #endregion

        #region Edge Cases

        [Test]
        public async Task test_empty_step_list_returns_empty_results()
        {
            var validator = new TestableStepValidator(new List<string>());
            var results = await validator.ValidateStepsAsync(
                new List<TestStep>(), projectId: 100);
            results.Should().BeEmpty();
        }

        [Test]
        public async Task test_null_step_list_returns_empty_results()
        {
            var validator = new TestableStepValidator(new List<string>());
            var results = await validator.ValidateStepsAsync(null, projectId: 100);
            results.Should().BeEmpty();
        }

        [Test]
        public async Task test_remove_invalid_steps_empty_set_returns_original()
        {
            var json = "{\"steps\":[{\"step_no\":1,\"action\":\"test\"}]}";
            var result = StepValidator.RemoveInvalidStepsFromJson(
                json, new HashSet<int>());
            result.Should().Be(json);
        }

        [Test]
        public async Task test_remove_invalid_steps_malformed_json_returns_original()
        {
            var badJson = "not valid json";
            var result = StepValidator.RemoveInvalidStepsFromJson(
                badJson, new HashSet<int> { 1 });
            result.Should().Be(badJson);
        }

        #endregion
    }
}
