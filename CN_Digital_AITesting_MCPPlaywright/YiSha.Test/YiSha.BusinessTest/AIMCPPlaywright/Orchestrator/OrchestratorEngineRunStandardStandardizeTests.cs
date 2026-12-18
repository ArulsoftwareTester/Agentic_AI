using FluentAssertions;
using NUnit.Framework;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Unit tests for StandardizeTestStepsForRunStandardAsync.
    ///
    /// Spec: unify-harness-update-flow-and-promote-intenthint (Task 7)
    ///
    /// After Task 7, the runtime LLM standardize call path has been removed.
    /// IsIntentHintDbSource is always true (Task 6), so the method always
    /// enters the db-mode block:
    ///   - FRESH case (testCaseId=0 or case not found): returns Success=true
    ///     with the original input unchanged (IntentHint applied from DB in Phase1).
    ///   - STALE case (testCaseId>0 and case edited after last harness):
    ///     returns Success=false with harness_not_run error.
    ///
    /// The legacy LLM call path (TSC decode + CallStandardizeLlmAsync) has
    /// been removed. Tests that verified LLM call behavior have been removed.
    /// </summary>
    [TestFixture]
    public class OrchestratorEngineRunStandardStandardizeTests
    {
        private const string OpenAiBaseUrl = "https://test-openai.local/v1";
        private const string OpenAiApiKey = "sk-test-key";
        private const string McpBaseUrl = "https://test-mcp.local";

        /// <summary>
        /// Build a sample TestStepComplete JSON (Mode 2 input with intent_hint).
        /// Used as input for StandardizeTestStepsForRunStandardAsync.
        /// </summary>
        private static string BuildMode2InputJson()
        {
            return "{\"steps\":[{\"step_no\":1,\"action\":\"Click 'CREATE NEW' button\",\"expectation\":\"\",\"intent_hint\":{\"context\":\"page\",\"action\":\"click\",\"target_type\":\"button\",\"label\":\"CREATE NEW\"}},{\"step_no\":2,\"action\":\"Select option 'IDBFAMSSP24P001' from Project dropdown\",\"expectation\":\"\",\"intent_hint\":{\"context\":\"form\",\"action\":\"select\",\"target_type\":\"dropdown\",\"label\":\"Project\",\"value\":\"IDBFAMSSP24P001\"}}]}";
        }

        /// <summary>
        /// Spec Task 7.4: Empty input returns failure with "empty" error message.
        /// This check runs before the IntentHintDbSource block, so it is unaffected
        /// by the Task 7 LLM removal.
        /// </summary>
        [Test]
        public async Task StandardizeTestStepsForRunStandardAsync_EmptyInput_ReturnsFailure()
        {
            // Arrange
            var engine = new OrchestratorEngine(OpenAiBaseUrl, OpenAiApiKey, McpBaseUrl);

            // Act
            var result = await engine.StandardizeTestStepsForRunStandardAsync(string.Empty, projectId: 100);

            // Assert
            result.Success.Should().BeFalse();
            result.ErrorMessage.Should().Contain("empty");
            result.StandardizedSteps.Should().BeNull();
        }

        /// <summary>
        /// Spec Task 7.4: Null input returns failure with "empty" error message.
        /// </summary>
        [Test]
        public async Task StandardizeTestStepsForRunStandardAsync_NullInput_ReturnsFailure()
        {
            // Arrange
            var engine = new OrchestratorEngine(OpenAiBaseUrl, OpenAiApiKey, McpBaseUrl);

            // Act
            var result = await engine.StandardizeTestStepsForRunStandardAsync(null, projectId: 100);

            // Assert
            result.Success.Should().BeFalse();
            result.ErrorMessage.Should().Contain("empty");
        }

        /// <summary>
        /// Spec Task 7.4: FRESH case (testCaseId=0, default) returns Success=true
        /// with the original input unchanged. No LLM call is made.
        ///
        /// After Task 6, IsIntentHintDbSource is always true. When testCaseId=0
        /// (not provided), the dirty-flag check is skipped and skipLlm stays true.
        /// The method returns Success=true with the original TestStepComplete.
        /// IntentHint is applied from DB later in Phase1 via IntentHintLoader.
        /// </summary>
        [Test]
        public async Task StandardizeTestStepsForRunStandardAsync_FreshCase_ReturnsOriginalInput()
        {
            // Arrange: non-empty input, testCaseId=0 (default → FRESH)
            var plainJson = BuildMode2InputJson();
            var engine = new OrchestratorEngine(OpenAiBaseUrl, OpenAiApiKey, McpBaseUrl);

            // Act
            var result = await engine.StandardizeTestStepsForRunStandardAsync(plainJson, projectId: 100);

            // Assert: Success=true, original input returned unchanged
            result.Success.Should().BeTrue();
            result.ErrorMessage.Should().BeNull();
            result.StandardizedSteps.Should().Be(plainJson);
        }

        /// <summary>
        /// Spec Task 7.4: FRESH case with Base64-encoded input returns Success=true
        /// with the original Base64 input unchanged. No LLM call is made.
        /// </summary>
        [Test]
        public async Task StandardizeTestStepsForRunStandardAsync_FreshCase_Base64Input_ReturnsOriginal()
        {
            // Arrange: Base64-encoded input, testCaseId=0 (default → FRESH)
            var rawJson = BuildMode2InputJson();
            var encodedInput = SecurityHelper.Base64Encoded(rawJson);
            var engine = new OrchestratorEngine(OpenAiBaseUrl, OpenAiApiKey, McpBaseUrl);

            // Act
            var result = await engine.StandardizeTestStepsForRunStandardAsync(encodedInput, projectId: 100);

            // Assert: Success=true, original Base64 input returned unchanged
            result.Success.Should().BeTrue();
            result.ErrorMessage.Should().BeNull();
            result.StandardizedSteps.Should().Be(encodedInput);
        }
    }
}
