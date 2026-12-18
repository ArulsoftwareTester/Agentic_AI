using System;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Phase 4.1 — Validates that credential values are not placeholder/invalid
    /// strings (e.g. "INVALID!@#$", "test", "password"). Used by the PreFlight
    /// check in PostTestCaseToAIAgentJob to fail fast on misconfigured credentials
    /// BEFORE execution starts, instead of letting the harness discover them
    /// mid-run.
    ///
    /// Security: this class performs pure string matching (no DB calls, no logging).
    /// Callers must NOT include the raw credential value in log messages — only
    /// the fact that it is a placeholder.
    ///
    /// Spec: harness-execution-failure-classification-and-feedback Phase 4.
    /// </summary>
    public static class CredentialValidator
    {
        // Case-insensitive exact-match placeholder patterns.
        // Conservative list: only values that are unambiguously placeholders.
        // Exact match (not Contains) so real credentials containing a substring
        // like "test" (e.g. "testuser@company.com") are NOT flagged.
        //
        // P-Fix-AdminCredReject (2026-08-17): Removed "admin" from placeholder list.
        // "admin" is a legitimate username (especially in local/dev environments and
        // the default admin account for the platform itself). Including it caused
        // all 84 harness-pipeline test cases to be rejected by the credential gate
        // (PostResult="Credential validation failed: Username is a placeholder value").
        // The placeholder list is meant to catch *unambiguous* placeholders like
        // "TODO" / "changeme" — not legitimate role-based usernames like "admin".
        private static readonly string[] PlaceholderExact = new[]
        {
            "INVALID!@#$",
            "test",
            "test123",
            "password",
            "<placeholder>",
            "TODO",
            "TBD",
            "changeme",
            "your_password_here",
            "xxx",
            "yyy"
        };

        /// <summary>
        /// Returns true if the value is a placeholder/invalid credential.
        /// Case-insensitive match against known placeholder patterns.
        /// </summary>
        public static bool IsPlaceholder(string value)
        {
            if (string.IsNullOrWhiteSpace(value))
            {
                return true;
            }

            for (int i = 0; i < PlaceholderExact.Length; i++)
            {
                if (string.Equals(value, PlaceholderExact[i], StringComparison.OrdinalIgnoreCase))
                {
                    return true;
                }
            }

            return false;
        }

        /// <summary>
        /// Validates an AgentAccountSecret credential pair.
        /// Returns (isValid, reason) where reason explains why it's invalid.
        /// Never includes the raw credential value in the reason (security) —
        /// only indicates which field is a placeholder.
        /// </summary>
        public static (bool isValid, string reason) Validate(string username, string password)
        {
            if (IsPlaceholder(username))
            {
                return (false, "Username is a placeholder value");
            }

            if (IsPlaceholder(password))
            {
                return (false, "Password is a placeholder value");
            }

            return (true, string.Empty);
        }
    }
}
