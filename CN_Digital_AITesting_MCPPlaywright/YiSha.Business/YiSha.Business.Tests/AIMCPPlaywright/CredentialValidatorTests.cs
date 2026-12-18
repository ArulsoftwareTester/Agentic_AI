using System;
using YiSha.Business.AIMCPPlaywright;
using Xunit;

namespace YiSha.Business.Tests.AIMCPPlaywright
{
    /// <summary>
    /// Phase 4.3 — Unit tests for <see cref="CredentialValidator"/>.
    /// Covers all placeholder patterns (case-insensitive exact match),
    /// empty/whitespace handling, and the <see cref="CredentialValidator.Validate"/>
    /// pair-validation entry point used by the PreFlight check.
    ///
    /// Spec: harness-execution-failure-classification-and-feedback Phase 4.
    /// </summary>
    public class CredentialValidatorTests
    {
        [Theory]
        // --- Placeholder patterns (exact match, case-insensitive) ---
        [InlineData("INVALID!@#$", true)]          // sentinel used by Phase 1-3 failing cases
        [InlineData("test", true)]                 // common placeholder
        [InlineData("Test123", true)]              // case-insensitive match of "test123"
        [InlineData("password", true)]
        [InlineData("admin", false)]               // P-Fix-AdminCredReject (2026-08-17): "admin" is a legitimate username
        [InlineData("TODO", true)]
        [InlineData("changeme", true)]
        [InlineData("your_password_here", true)]
        [InlineData("xxx", true)]
        [InlineData("yyy", true)]
        [InlineData("<placeholder>", true)]
        [InlineData("TBD", true)]
        // --- Empty / whitespace ---
        [InlineData("", true)]                     // empty
        [InlineData("   ", true)]                  // whitespace
        // --- Valid credentials (must NOT be flagged) ---
        [InlineData("john.doe@company.com", false)]
        [InlineData("Sup3rS3cur3!Pass", false)]
        [InlineData("admin@company.com", false)]   // contains "admin" but is not exact match
        [InlineData("testuser@company.com", false)]// contains "test" but is not exact match
        public void IsPlaceholder_ReturnsExpected(string value, bool expected)
        {
            var actual = CredentialValidator.IsPlaceholder(value);
            Assert.Equal(expected, actual);
        }

        [Fact]
        public void Validate_bothPlaceholder_ReturnsInvalid()
        {
            var (isValid, reason) = CredentialValidator.Validate("test", "password");

            Assert.False(isValid);
            Assert.Contains("placeholder", reason, StringComparison.OrdinalIgnoreCase);
        }

        [Fact]
        public void Validate_validCredentials_ReturnsValid()
        {
            var (isValid, reason) = CredentialValidator.Validate("admin@company.com", "RealPass123!");

            Assert.True(isValid);
            Assert.Equal(string.Empty, reason);
        }

        [Fact]
        public void Validate_usernamePlaceholderOnly_ReturnsInvalidWithUsernameReason()
        {
            // Username is placeholder, password is real → invalid, reason mentions Username.
            var (isValid, reason) = CredentialValidator.Validate("INVALID!@#$", "RealPass123!");

            Assert.False(isValid);
            Assert.Contains("Username", reason, StringComparison.OrdinalIgnoreCase);
        }

        [Fact]
        public void Validate_passwordPlaceholderOnly_ReturnsInvalidWithPasswordReason()
        {
            // Username is real, password is placeholder → invalid, reason mentions Password.
            var (isValid, reason) = CredentialValidator.Validate("real.user@company.com", "test");

            Assert.False(isValid);
            Assert.Contains("Password", reason, StringComparison.OrdinalIgnoreCase);
        }

        [Fact]
        public void Validate_neverExposesRawCredentialValue()
        {
            // Security: the reason must NOT contain the raw placeholder value.
            var sentinel = "INVALID!@#$";
            var (isValid, reason) = CredentialValidator.Validate(sentinel, "RealPass123!");

            Assert.False(isValid);
            Assert.DoesNotContain(sentinel, reason, StringComparison.OrdinalIgnoreCase);
        }
    }
}
