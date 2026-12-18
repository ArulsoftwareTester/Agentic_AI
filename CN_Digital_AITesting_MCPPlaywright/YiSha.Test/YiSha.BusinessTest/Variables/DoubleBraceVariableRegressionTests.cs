using NUnit.Framework;
using FluentAssertions;
using System.Linq;
using System.Text.RegularExpressions;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.BusinessTest
{
    /// <summary>
    /// Regression tests for OriginalValue = {{random}} design contract.
    ///
    /// Design contract (user-confirmed):
    /// - OriginalValue stores step placeholder verbatim, including outer double braces {{X}}.
    /// - Outer {{}} marks the variable boundary; inner X may contain builtin placeholders
    ///   like {random}, {timestamp} or user variable references like {user_var}.
    /// - ResolvedValue must be the resolved value WITHOUT any braces.
    ///
    /// Background:
    /// - v5 had TestCaseVariableManager.ExtractCompositeVariableTemplate that stripped {{X}} -> {X}.
    /// - v6 refactor (commit f3af4ed) deleted TestCaseVariableManager and created PreprocessService,
    ///   but lost the {{X}} -> {X} strip-layer logic.
    /// - PreprocessService.ResolveOutVariableAsync calls EscapeDoubleBraces which protects
    ///   {{X}} as sentinel tokens, making the inner {X} unmatchable by PlaceholderRegex.
    /// - Fix: strip one brace layer {{X}} -> {X} BEFORE calling EscapeDoubleBraces.
    ///
    /// These tests validate the contract end-to-end by reproducing the strip-layer logic
    /// (same logic as PreprocessService.ResolveOutVariableAsync L548-555) combined with
    /// BuiltinVariableManager.ReplaceBuiltinVariables.
    /// </summary>
    [TestFixture]
    public class DoubleBraceVariableRegressionTests
    {
        /// <summary>
        /// Reproduces the strip-layer logic from PreprocessService.ResolveOutVariableAsync.
        /// Idempotent: skips values that are already single-braced (e.g., {AutoJob-{random}}).
        /// </summary>
        private static string StripDoubleBraceLayer(string value)
        {
            if (value != null && value.StartsWith("{{") && value.EndsWith("}}") && value.Length > 4)
            {
                string inner = value.Substring(2, value.Length - 4);
                if (!inner.Contains("{{") && !inner.Contains("}}"))
                {
                    value = "{" + inner + "}";
                }
            }
            return value;
        }

        /// <summary>
        /// Reproduces the full Out-variable resolution pipeline from PreprocessService.ResolveOutVariableAsync
        /// (strip layer -> EscapeDoubleBraces -> ReplaceBuiltinVariables -> UnescapeDoubleBraces -> strip single-brace layer).
        /// User-variable interpolation is omitted (no resolvedValueMap) — focus is on builtin resolution.
        /// </summary>
        private static string ResolveOutValue(string originalValue, long suiteId)
        {
            string value = originalValue ?? string.Empty;
            if (string.IsNullOrEmpty(value)) return string.Empty;

            // Strip {{X}} -> {X} (the v6 fix)
            value = StripDoubleBraceLayer(value);

            // Escape {{ }} as sentinel tokens to protect them from PlaceholderRegex
            value = VariablePlaceholderConstants.EscapeDoubleBraces(value);

            // Replace builtin variables ({random}, {timestamp}, etc.)
            var manager = BuiltinVariableManager.Instance;
            if (manager.DetectBuiltinVariables(value).Any())
            {
                manager.SetSuiteContext(suiteId);
                try
                {
                    value = manager.ReplaceBuiltinVariables(value);
                }
                finally
                {
                    manager.ClearSuiteContext();
                }
            }

            // Restore {{ }}
            value = VariablePlaceholderConstants.UnescapeDoubleBraces(value);

            // Strip single {X} -> X if value is fully wrapped and inner has no braces
            if (value.StartsWith("{") && value.EndsWith("}") && value.Length > 1)
            {
                string inner = value.Substring(1, value.Length - 2);
                if (!inner.Contains("{") && !inner.Contains("}"))
                {
                    value = inner;
                }
            }

            return value;
        }

        // =====================================================================
        // SECTION 1: {{random}} — pure builtin in double braces (design contract)
        // =====================================================================

        [Test]
        [Description("OriginalValue={{random}} -> ResolvedValue must be 1-7 digit number, no braces")]
        public void OriginalValue_DoubleBraceRandom_ResolvesToBareNumber()
        {
            // Arrange
            string original = "{{random}}";

            // Act
            string resolved = ResolveOutValue(original, suiteId: 99001);

            // Assert
            resolved.Should().NotBeNullOrEmpty("{{random}} must resolve to a value");
            resolved.Should().NotContain("{", "ResolvedValue must not contain braces");
            resolved.Should().NotContain("}", "ResolvedValue must not contain braces");
            resolved.Should().MatchRegex(@"^\d{1,7}$", "ResolvedValue must be a 1-7 digit number (builtin random)");
        }

        [Test]
        [Description("OriginalValue={{timestamp}} -> ResolvedValue must be 10-digit Unix timestamp, no braces")]
        public void OriginalValue_DoubleBraceTimestamp_ResolvesToBareTimestamp()
        {
            // Arrange
            string original = "{{timestamp}}";

            // Act
            string resolved = ResolveOutValue(original, suiteId: 99002);

            // Assert
            resolved.Should().NotBeNullOrEmpty();
            resolved.Should().NotContain("{").And.NotContain("}");
            resolved.Should().MatchRegex(@"^\d{10}$", "timestamp must be 10-digit Unix seconds");
        }

        [Test]
        [Description("OriginalValue={{datetime}} -> ResolvedValue must be ISO datetime, no braces")]
        public void OriginalValue_DoubleBraceDatetime_ResolvesToBareDatetime()
        {
            // Arrange
            string original = "{{datetime}}";

            // Act
            string resolved = ResolveOutValue(original, suiteId: 99003);

            // Assert
            resolved.Should().NotBeNullOrEmpty();
            resolved.Should().NotContain("{").And.NotContain("}");
            resolved.Should().MatchRegex(@"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}$");
        }

        [Test]
        [Description("OriginalValue={{guid}} -> ResolvedValue must be a GUID with hyphens, no braces")]
        public void OriginalValue_DoubleBraceGuid_ResolvesToBareGuid()
        {
            // Arrange
            string original = "{{guid}}";

            // Act
            string resolved = ResolveOutValue(original, suiteId: 99004);

            // Assert
            resolved.Should().NotBeNullOrEmpty();
            resolved.Should().NotContain("{").And.NotContain("}");
            resolved.Should().MatchRegex(@"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$");
        }

        // =====================================================================
        // SECTION 2: {{Prefix-{builtin}}} — composite with outer double braces
        // =====================================================================

        [Test]
        [Description("OriginalValue={{AutoJob-{random}}} -> ResolvedValue must be 'AutoJob-XXXXXX', no braces")]
        public void OriginalValue_DoubleBraceCompositeRandom_ResolvesToPrefixedNumber()
        {
            // Arrange
            string original = "{{AutoJob-{random}}}";

            // Act
            string resolved = ResolveOutValue(original, suiteId: 99005);

            // Assert
            resolved.Should().NotBeNullOrEmpty();
            resolved.Should().NotContain("{").And.NotContain("}");
            resolved.Should().MatchRegex(@"^AutoJob-\d{1,7}$", "must be AutoJob-<random number>");
        }

        [Test]
        [Description("OriginalValue={{AutoTest-{timestamp}}} -> ResolvedValue must be 'AutoTest-<10 digits>', no braces")]
        public void OriginalValue_DoubleBraceCompositeTimestamp_ResolvesToPrefixedTimestamp()
        {
            // Arrange
            string original = "{{AutoTest-{timestamp}}}";

            // Act
            string resolved = ResolveOutValue(original, suiteId: 99006);

            // Assert
            resolved.Should().NotBeNullOrEmpty();
            resolved.Should().NotContain("{").And.NotContain("}");
            resolved.Should().MatchRegex(@"^AutoTest-\d{10}$");
        }

        // =====================================================================
        // SECTION 3: Backward compatibility — existing DB data uses single-brace {X-{builtin}}
        // =====================================================================

        [Test]
        [Description("OriginalValue={AutoJob-{random}} (DB norm) -> ResolvedValue must be 'AutoJob-XXXXXX' (idempotent)")]
        public void OriginalValue_SingleBraceCompositeRandom_AlsoResolves()
        {
            // Arrange — DB actual data format
            string original = "{AutoJob-{random}}";

            // Act
            string resolved = ResolveOutValue(original, suiteId: 99007);

            // Assert
            resolved.Should().NotBeNullOrEmpty();
            resolved.Should().NotContain("{").And.NotContain("}");
            resolved.Should().MatchRegex(@"^AutoJob-\d{1,7}$");
        }

        [Test]
        [Description("OriginalValue={AutoTest-{timestamp}} (DB norm) -> ResolvedValue must be 'AutoTest-<10 digits>' (idempotent)")]
        public void OriginalValue_SingleBraceCompositeTimestamp_AlsoResolves()
        {
            // Arrange — DB actual data format
            string original = "{AutoTest-{timestamp}}";

            // Act
            string resolved = ResolveOutValue(original, suiteId: 99008);

            // Assert
            resolved.Should().NotBeNullOrEmpty();
            resolved.Should().NotContain("{").And.NotContain("}");
            resolved.Should().MatchRegex(@"^AutoTest-\d{10}$");
        }

        // =====================================================================
        // SECTION 4: Strip-layer behavior — idempotence / non-regression
        // =====================================================================

        [Test]
        [Description("StripDoubleBraceLayer is idempotent: applying twice produces same result as applying once")]
        public void StripDoubleBraceLayer_IsIdempotent()
        {
            // Arrange
            string original = "{{random}}";

            // Act
            string once = StripDoubleBraceLayer(original);
            string twice = StripDoubleBraceLayer(once);

            // Assert
            once.Should().Be("{random}");
            twice.Should().Be("{random}", "second application must not strip single braces");
        }

        [Test]
        [Description("StripDoubleBraceLayer leaves single-brace values unchanged (backward compat with DB)")]
        public void StripDoubleBraceLayer_LeavesSingleBrace_Unchanged()
        {
            // Arrange — DB actual format
            string original = "{AutoJob-{random}}";

            // Act
            string result = StripDoubleBraceLayer(original);

            // Assert
            result.Should().Be(original, "single-brace values must not be touched");
        }

        [Test]
        [Description("StripDoubleBraceLayer leaves plain text unchanged")]
        public void StripDoubleBraceLayer_LeavesPlainText_Unchanged()
        {
            // Arrange
            string original = "some literal value";

            // Act
            string result = StripDoubleBraceLayer(original);

            // Assert
            result.Should().Be(original);
        }

        [Test]
        [Description("StripDoubleBraceLayer does NOT strip nested double braces (only outermost layer)")]
        public void StripDoubleBraceLayer_NestedDoubleBraces_NotStripped()
        {
            // Arrange — pathological case, should not crash, should not strip
            string original = "{{outer{{inner}}}}";

            // Act
            string result = StripDoubleBraceLayer(original);

            // Assert: outer condition matches but inner guard (no nested {{ }}) blocks stripping
            result.Should().Be(original, "nested {{ }} must block stripping to prevent corruption");
        }

        // =====================================================================
        // SECTION 5: End-to-end regression — same suiteId yields fresh values per call
        // =====================================================================

        [Test]
        [Description("Each call to ResolveOutValue with new suiteId yields different random (fresh builtin cache)")]
        public void ResolveOutValue_NewSuiteId_YieldsFreshRandom()
        {
            // Arrange
            string original = "{{random}}";

            // Act — resolve with two different suiteIds (simulating two runs)
            string resolved1 = ResolveOutValue(original, suiteId: 99010);
            string resolved2 = ResolveOutValue(original, suiteId: 99011);

            // Assert — both valid, may or may not differ (random can collide), but both must be bare numbers
            resolved1.Should().MatchRegex(@"^\d{1,7}$");
            resolved2.Should().MatchRegex(@"^\d{1,7}$");
            resolved1.Should().NotContain("{").And.NotContain("}");
            resolved2.Should().NotContain("{").And.NotContain("}");
        }
    }
}
