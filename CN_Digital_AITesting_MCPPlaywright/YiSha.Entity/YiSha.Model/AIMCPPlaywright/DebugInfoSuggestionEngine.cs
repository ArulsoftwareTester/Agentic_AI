using System;
using System.Text.RegularExpressions;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// Rule-based suggestion engine for DebugInfo entries.
    /// Generates actionable Quick Fix suggestions based on error pattern matching.
    /// </summary>
    public static class DebugInfoSuggestionEngine
    {
        /// <summary>
        /// Generate a specific, actionable suggestion based on error pattern matching.
        /// Returns null if no pattern matches (caller should use fallback).
        /// </summary>
        public static string GenerateSuggestion(
            string errorMessage,
            string category,
            string phase = null,
            string executionSource = null,
            string action = null,
            string variableName = null,
            string providerCase = null)
        {
            if (string.IsNullOrEmpty(errorMessage)) return null;

            // 1. Ambiguous locator — strict mode violation
            if (errorMessage.Contains("strict mode") || errorMessage.Contains("resolved to"))
            {
                var match = Regex.Match(errorMessage, @"resolved to (\d+) elements");
                var count = match.Success ? match.Groups[1].Value : "multiple";
                var actionDesc = !string.IsNullOrEmpty(action) ? $"\"{action}\"" : "the step";
                return $"Step description {actionDesc} matched {count} elements, " +
                       $"add a more specific description like '{action} in the [form/section] name'";
            }

            // 2. Element not found
            if (errorMessage.Contains("waiting for selector") ||
                errorMessage.Contains("no element") ||
                errorMessage.Contains("no matching element") ||
                errorMessage.Contains("Element is not attached"))
            {
                return "Target element not found, " +
                       "possible causes: page not fully loaded, page structure changed, or element is inside an iframe";
            }

            // 3. Popup/dialog blocking
            if (errorMessage.Contains("popup", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("dialog", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("overlay", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("intercept", StringComparison.OrdinalIgnoreCase))
            {
                return "A popup or dialog is blocking the operation, " +
                       "add a dismiss_popup step before this action, or check the popup handling logic";
            }

            // 4. Variable not resolved
            if (errorMessage.Contains("{") && errorMessage.Contains("}") ||
                errorMessage.Contains("unresolved", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("not replaced", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("not resolved", StringComparison.OrdinalIgnoreCase))
            {
                var varHint = !string.IsNullOrEmpty(variableName) ? $"variable '{variableName}'" : "the variable";
                var providerHint = !string.IsNullOrEmpty(providerCase) ? $", ensure provider case '{providerCase}' runs first" : "";
                return $"{varHint} was not replaced with an actual value{providerHint}. " +
                       "Check the variable dependency chain and provider case execution order";
            }

            // 5. Login/authentication failure
            if (errorMessage.Contains("login", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("OTP", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("authentication", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("MFA", StringComparison.OrdinalIgnoreCase))
            {
                return "Login or authentication failed, " +
                       "check OTP configuration, login credentials, and MFA trust settings";
            }

            // 6. Timeout
            if (errorMessage.Contains("timeout", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("timed out", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("Timeout", StringComparison.OrdinalIgnoreCase))
            {
                return "Operation timed out, " +
                       "check network connectivity, page load time, and whether the target service is reachable";
            }

            // 7. Navigation failure
            if (errorMessage.Contains("navigate", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("menu", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("breadcrumb", StringComparison.OrdinalIgnoreCase))
            {
                return "Navigation failed, " +
                       "use the full menu path (e.g. 'RECRUITMENT,Jobs' instead of just 'Jobs'), " +
                       "or check if the menu structure has changed";
            }

            // 8. Dependency missing
            if (string.Equals(category, "Dependency", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("no provider", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("dependency", StringComparison.OrdinalIgnoreCase))
            {
                var depVarHint = !string.IsNullOrEmpty(variableName) ? $" for variable '{variableName}'" : "";
                var depProviderHint = !string.IsNullOrEmpty(providerCase) ? $", or add provider case '{providerCase}'" : "";
                return $"Missing dependency{depVarHint}, " +
                       $"check step dependency order and execution sequence{depProviderHint}";
            }

            // 9. Environment configuration
            if (errorMessage.Contains("environment", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("AgentAccountSecret", StringComparison.OrdinalIgnoreCase) ||
                errorMessage.Contains("EnvironmentId", StringComparison.OrdinalIgnoreCase) ||
                (errorMessage.Contains("not found", StringComparison.OrdinalIgnoreCase) && string.Equals(category, "System", StringComparison.OrdinalIgnoreCase)))
            {
                return "Environment configuration issue, " +
                       "check environment settings and AgentAccount association in site configuration";
            }

            return null;
        }
    }
}
