using FluentAssertions;
using NUnit.Framework;
using YiSha.Admin.WebApi.Controllers;

namespace YiSha.BusinessTest.AIMCPPlaywright.Controllers
{
    /// <summary>
    /// Theme 3 — Unit tests for TestCaseController.IsPlaceholderUsername.
    ///
    /// Verifies the credential-validation guard's placeholder pattern matching.
    /// IsPlaceholderUsername is a pure (DB-free) static function so every
    /// placeholder pattern can be exercised deterministically without spinning
    /// up a controller instance or touching the database.
    ///
    /// Context: 3 test cases failed with "MCP login failed: Check credentials
    /// (user=INVALID!@#$)". The AgentAccountSecret record bound to the
    /// environment had a placeholder AccountName. The guard rejects placeholder
    /// usernames BEFORE the MCP login tool is dispatched so no wasted browser
    /// session is spawned.
    /// </summary>
    [TestFixture]
    public class ValidateEnvironmentCredentialsTests
    {
        // ── Rejected placeholder patterns ────────────────────────────────────

        [Test]
        public void IsPlaceholderUsername_INVALID_Rejected()
        {
            TestCaseController.IsPlaceholderUsername("INVALID").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_invalid_user_Rejected_Substring()
        {
            // "invalid" is a substring match → rejected.
            TestCaseController.IsPlaceholderUsername("invalid_user").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_PLACEHOLDER_Rejected()
        {
            TestCaseController.IsPlaceholderUsername("PLACEHOLDER").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_TEST_USER_Rejected()
        {
            TestCaseController.IsPlaceholderUsername("TEST_USER").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_dummy_Rejected()
        {
            TestCaseController.IsPlaceholderUsername("dummy").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_changeme_Rejected()
        {
            TestCaseController.IsPlaceholderUsername("changeme").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_TODO_Rejected_ExactCaseInsensitive()
        {
            // "todo" is an exact (case-insensitive) match → rejected.
            TestCaseController.IsPlaceholderUsername("TODO").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_Empty_Rejected()
        {
            TestCaseController.IsPlaceholderUsername("").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_Whitespace_Rejected()
        {
            TestCaseController.IsPlaceholderUsername("   ").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_InvalidSpecialChars_Rejected()
        {
            // The exact placeholder that caused the 3 failing runs.
            TestCaseController.IsPlaceholderUsername("INVALID!@#$").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_your_username_here_Rejected()
        {
            // Matches both "your_*" (prefix) and "*_here" (suffix).
            TestCaseController.IsPlaceholderUsername("your_username_here").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_test_example_com_Rejected()
        {
            // Matches "*@example.com" (suffix).
            TestCaseController.IsPlaceholderUsername("test@example.com").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_your_prefix_Alone_Rejected()
        {
            TestCaseController.IsPlaceholderUsername("your_name").Should().BeTrue();
        }

        [Test]
        public void IsPlaceholderUsername_here_suffix_Alone_Rejected()
        {
            TestCaseController.IsPlaceholderUsername("fill_me_here").Should().BeTrue();
        }

        // ── Valid (non-placeholder) usernames pass ───────────────────────────

        [Test]
        public void IsPlaceholderUsername_admin_Passes()
        {
            TestCaseController.IsPlaceholderUsername("admin").Should().BeFalse();
        }

        [Test]
        public void IsPlaceholderUsername_RealEmail_Passes()
        {
            // A real corporate email must NOT be flagged (only *@example.com is).
            TestCaseController.IsPlaceholderUsername("john.doe@company.com").Should().BeFalse();
        }

        [Test]
        public void IsPlaceholderUsername_RealUser_Passes()
        {
            TestCaseController.IsPlaceholderUsername("svc.autotest").Should().BeFalse();
        }
    }
}
