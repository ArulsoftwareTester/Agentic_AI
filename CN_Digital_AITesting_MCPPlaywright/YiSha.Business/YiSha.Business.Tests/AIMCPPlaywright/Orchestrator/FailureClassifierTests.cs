using YiSha.Business.AIMCPPlaywright.Orchestrator;
using Xunit;

namespace YiSha.Business.Tests.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Phase 2.2.3 — Unit tests for <see cref="FailureClassifier"/>.
    /// Covers all 4 classification rules (ENV / TEST_DATA / EXEC / NONE)
    /// plus the <see cref="FailureClassifier.ToDisplayString"/> helper.
    /// </summary>
    public class FailureClassifierTests
    {
        [Theory]
        // --- ENV (Rule 2) ---
        [InlineData("Page.goto: net::ERR_CONNECTION_REFUSED at http://localhost:5173/login", FailureCategoryEnum.ENV)]
        [InlineData("net::ERR_CONNECTION_TIMED_OUT", FailureCategoryEnum.ENV)]
        [InlineData("net::ERR_NAME_NOT_RESOLVED", FailureCategoryEnum.ENV)]
        [InlineData("MCP login failed: Page.goto timeout", FailureCategoryEnum.ENV)]
        [InlineData("MCP service unreachable", FailureCategoryEnum.ENV)]
        // --- TEST_DATA (Rule 3) ---
        [InlineData("Testing Coworker login failed: still on login page (http://localhost:5173/login). Check credentials (user=INVALID!@#$).", FailureCategoryEnum.TEST_DATA)]
        [InlineData("AgentAccountSecret not found", FailureCategoryEnum.TEST_DATA)]
        [InlineData("Credential validation failed: placeholder value detected", FailureCategoryEnum.TEST_DATA)]
        // --- EXEC (Rule 4 / default) ---
        [InlineData("Button 'Remove' not found in form", FailureCategoryEnum.EXEC)]
        [InlineData("No table found on page", FailureCategoryEnum.EXEC)]
        [InlineData("L1Verify false-pass detected", FailureCategoryEnum.EXEC)]
        public void Classify_ReturnsExpectedCategory(string errorMessage, FailureCategoryEnum expected)
        {
            var actual = FailureClassifier.Classify(errorMessage);
            Assert.Equal(expected, actual);
        }

        // null/empty inputs need an object-array InlineData so the compiler can
        // resolve the (string, enum) signature alongside null / "" literals.
        [Theory]
        [InlineData("", FailureCategoryEnum.NONE)]
        [InlineData(null, FailureCategoryEnum.NONE)]
        public void Classify_NullOrEmpty_ReturnsNone(string errorMessage, FailureCategoryEnum expected)
        {
            var actual = FailureClassifier.Classify(errorMessage);
            Assert.Equal(expected, actual);
        }

        [Theory]
        [InlineData(FailureCategoryEnum.NONE, "NONE")]
        [InlineData(FailureCategoryEnum.ENV, "ENV")]
        [InlineData(FailureCategoryEnum.TEST_DATA, "TEST_DATA")]
        [InlineData(FailureCategoryEnum.HARNESS, "HARNESS")]
        [InlineData(FailureCategoryEnum.EXEC, "EXEC")]
        public void ToDisplayString_ReturnsEnumName(FailureCategoryEnum category, string expected)
        {
            var actual = FailureClassifier.ToDisplayString(category);
            Assert.Equal(expected, actual);
        }
    }
}
