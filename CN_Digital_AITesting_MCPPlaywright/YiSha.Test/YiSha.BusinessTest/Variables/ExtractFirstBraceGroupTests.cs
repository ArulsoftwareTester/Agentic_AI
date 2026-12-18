using NUnit.Framework;
using FluentAssertions;
using System.Collections.Generic;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.BusinessTest
{
    /// <summary>
    /// Direct-logic tests for TestCaseVariableManager.ExtractOriginalValueFromStep
    /// and its private helper ExtractFirstBraceGroup.
    ///
    /// Design contract (user-confirmed):
    /// - Step action text may contain {{X}} as a variable placeholder boundary.
    /// - OriginalValue must store the verbatim {{X}} (outer double braces preserved).
    /// - Inner X may contain builtin placeholders like {random} or {timestamp}.
    /// - For single-brace form {X} (DB norm), OriginalValue = {X} (single brace preserved).
    ///
    /// Bug history:
    /// - ExtractFirstBraceGroup used to skip {{ and }} as if they were Python f-string escapes,
    ///   which stripped one brace layer and corrupted OriginalValue (e.g., {{random}} → null →
    ///   fallback to {userVarName}).
    /// - Fix P-Fix-DoubleBracePreserve: track depth by counting all { and } chars; return
    ///   the entire outermost brace group verbatim.
    /// </summary>
    [TestFixture]
    public class ExtractFirstBraceGroupTests
    {
        private TestCaseVariableManager _manager;
        private TestCaseService _testCaseService;
        private BuiltinVariableManager _builtinManager;

        [SetUp]
        public void SetUp()
        {
            _manager = new TestCaseVariableManager();
            _testCaseService = new TestCaseService();
            _builtinManager = BuiltinVariableManager.Instance;
        }

        // =====================================================================
        // SECTION 1: Pure double-brace {{X}} — design contract form
        // =====================================================================

        [Test]
        [Description("Step action = 'Enter {{random}} in the input' → OriginalValue = {{random}} (verbatim)")]
        public void ExtractOriginalValueFromStep_PureDoubleBraceRandom_ReturnsVerbatimDoubleBrace()
        {
            // Arrange
            string action = "Enter {{random}} in the input";

            // Act
            string result = _manager.ExtractOriginalValueFromStep(
                "MyVar", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            // Assert
            result.Should().Be("{{random}}", "OriginalValue must preserve outer double braces");
        }

        [Test]
        [Description("Step action = 'Use {{timestamp}} as id' → OriginalValue = {{timestamp}}")]
        public void ExtractOriginalValueFromStep_PureDoubleBraceTimestamp_ReturnsVerbatim()
        {
            string action = "Use {{timestamp}} as id";

            string result = _manager.ExtractOriginalValueFromStep(
                "TS", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{{timestamp}}");
        }

        [Test]
        [Description("Step action = 'Create {{datetime}} marker' → OriginalValue = {{datetime}}")]
        public void ExtractOriginalValueFromStep_PureDoubleBraceDatetime_ReturnsVerbatim()
        {
            string action = "Create {{datetime}} marker";

            string result = _manager.ExtractOriginalValueFromStep(
                "DT", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{{datetime}}");
        }

        [Test]
        [Description("Step action = 'Use {{guid}} as key' → OriginalValue = {{guid}}")]
        public void ExtractOriginalValueFromStep_PureDoubleBraceGuid_ReturnsVerbatim()
        {
            string action = "Use {{guid}} as key";

            string result = _manager.ExtractOriginalValueFromStep(
                "G", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{{guid}}");
        }

        // =====================================================================
        // SECTION 2: Composite {{Prefix-{builtin}}} — outer double + inner single
        // =====================================================================

        [Test]
        [Description("Step action = 'Enter {{AutoJob-{random}}} in field' → OriginalValue = {{AutoJob-{random}}}")]
        public void ExtractOriginalValueFromStep_CompositeDoubleBraceRandom_ReturnsVerbatim()
        {
            // Arrange
            string action = "Enter {{AutoJob-{random}}} in field";

            // Act
            string result = _manager.ExtractOriginalValueFromStep(
                "Job", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            // Assert
            result.Should().Be("{{AutoJob-{random}}}", "composite form must preserve both brace layers");
        }

        [Test]
        [Description("Step action = 'Use {{AutoTest-{timestamp}}} as name' → OriginalValue = {{AutoTest-{timestamp}}}")]
        public void ExtractOriginalValueFromStep_CompositeDoubleBraceTimestamp_ReturnsVerbatim()
        {
            string action = "Use {{AutoTest-{timestamp}}} as name";

            string result = _manager.ExtractOriginalValueFromStep(
                "TN", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{{AutoTest-{timestamp}}}");
        }

        [Test]
        [Description("Step action = 'Set {{'auto_job{datetime}'}} as job' → OriginalValue preserves inner quotes and builtin")]
        public void ExtractOriginalValueFromStep_CompositeWithQuotes_PreservesInnerContent()
        {
            // Arrange
            string action = "Set {{'auto_job{datetime}'}} as job";

            // Act
            string result = _manager.ExtractOriginalValueFromStep(
                "JN", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            // Assert
            result.Should().Be("{{'auto_job{datetime}'}}");
        }

        // =====================================================================
        // SECTION 3: Single-brace {X} — backward compat with existing DB data
        // =====================================================================

        [Test]
        [Description("Step action = 'Enter {random} in field' → OriginalValue = {random} (single-brace form preserved)")]
        public void ExtractOriginalValueFromStep_SingleBraceRandom_ReturnsSingleBrace()
        {
            // Arrange — DB norm format
            string action = "Enter {random} in field";

            // Act
            string result = _manager.ExtractOriginalValueFromStep(
                "R", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            // Assert
            result.Should().Be("{random}");
        }

        [Test]
        [Description("Step action = 'Enter {AutoJob-{random}}' → OriginalValue = {AutoJob-{random}} (single-brace composite)")]
        public void ExtractOriginalValueFromStep_SingleBraceCompositeRandom_ReturnsSingleBrace()
        {
            // Arrange — DB actual data format
            string action = "Enter {AutoJob-{random}}";

            // Act
            string result = _manager.ExtractOriginalValueFromStep(
                "Job", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            // Assert
            result.Should().Be("{AutoJob-{random}}");
        }

        // =====================================================================
        // SECTION 4: Expectation field extraction
        // =====================================================================

        [Test]
        [Description("action=null, expectation='Should see {{random}}' → OriginalValue = {{random}}")]
        public void ExtractOriginalValueFromStep_NullAction_ExtractsFromExpectation()
        {
            string expectation = "Should see {{random}}";

            string result = _manager.ExtractOriginalValueFromStep(
                "V", null, expectation, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{{random}}");
        }

        [Test]
        [Description("action has no braces, expectation has {{X}} → extracts from expectation")]
        public void ExtractOriginalValueFromStep_NoBraceInAction_ExtractsFromExpectation()
        {
            string action = "Click submit button";
            string expectation = "Result should contain {{timestamp}}";

            string result = _manager.ExtractOriginalValueFromStep(
                "TS", action, expectation, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{{timestamp}}");
        }

        // =====================================================================
        // SECTION 5: Fallback — no braces anywhere
        // =====================================================================

        [Test]
        [Description("No braces in action or expectation → fallback to {userVarName}")]
        public void ExtractOriginalValueFromStep_NoBraces_FallsBackToUserVarName()
        {
            string action = "Click submit";
            string expectation = "Button clicked";

            string result = _manager.ExtractOriginalValueFromStep(
                "MyVar", action, expectation, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{MyVar}");
        }

        [Test]
        [Description("Empty action and expectation → fallback to {userVarName}")]
        public void ExtractOriginalValueFromStep_EmptyTexts_FallsBackToUserVarName()
        {
            string result = _manager.ExtractOriginalValueFromStep(
                "Empty", "", "", _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{Empty}");
        }

        [Test]
        [Description("Null action and expectation → fallback to {userVarName}")]
        public void ExtractOriginalValueFromStep_NullTexts_FallsBackToUserVarName()
        {
            string result = _manager.ExtractOriginalValueFromStep(
                "Null", null, null, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{Null}");
        }

        // =====================================================================
        // SECTION 6: Edge cases — multiple brace groups, first one wins
        // =====================================================================

        [Test]
        [Description("Multiple {{X}} groups in action → returns first one")]
        public void ExtractOriginalValueFromStep_MultipleDoubleBraceGroups_ReturnsFirst()
        {
            string action = "Set {{random}} then {{timestamp}}";

            string result = _manager.ExtractOriginalValueFromStep(
                "V", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{{random}}");
        }

        [Test]
        [Description("Mixed single and double brace: {{X}} before {Y} → returns {{X}}")]
        public void ExtractOriginalValueFromStep_MixedDoubleAndSingleBrace_ReturnsFirst()
        {
            string action = "Use {{random}} and {timestamp}";

            string result = _manager.ExtractOriginalValueFromStep(
                "V", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{{random}}");
        }

        [Test]
        [Description("Single brace before double brace: {X} then {{Y}} → returns {X}")]
        public void ExtractOriginalValueFromStep_SingleBeforeDouble_ReturnsSingle()
        {
            string action = "Use {timestamp} then {{random}}";

            string result = _manager.ExtractOriginalValueFromStep(
                "V", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            result.Should().Be("{timestamp}");
        }

        // =====================================================================
        // SECTION 7: Regression — bug that was fixed
        // =====================================================================

        [Test]
        [Description("Regression: {{random}} must NOT be stripped to {random} or null")]
        public void Regression_DoubleBraceRandom_NotStrippedToSingleBrace()
        {
            // Bug: ExtractFirstBraceGroup used to skip {{ and }} as Python f-string escapes,
            // returning null for {{random}}, which caused fallback to {userVarName}.

            string action = "Enter {{random}} in field";

            string result = _manager.ExtractOriginalValueFromStep(
                "MyVar", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            // Before fix: result was "{MyVar}" (fallback) — wrong
            // After fix: result is "{{random}}" — correct
            result.Should().Be("{{random}}");
            result.Should().NotBe("{MyVar}", "fallback must not be used when {{X}} is present");
            result.Should().NotBe("{random}", "double braces must not be stripped to single");
        }

        [Test]
        [Description("Regression: {{AutoJob-{random}}} must NOT be stripped to {AutoJob-{random}}")]
        public void Regression_CompositeDoubleBrace_NotStrippedToSingleBrace()
        {
            // Bug: ExtractFirstBraceGroup used to skip {{ and }} as Python f-string escapes,
            // returning inner {random} for {{AutoJob-{random}}}, instead of the full group.

            string action = "Enter {{AutoJob-{random}}}";

            string result = _manager.ExtractOriginalValueFromStep(
                "Job", action, null, _testCaseService, _builtinManager, isOutVariable: true);

            // Before fix: result might be "{random}" (inner only) or "{Job}" (fallback)
            // After fix: result is "{{AutoJob-{random}}}" — correct
            result.Should().Be("{{AutoJob-{random}}}");
            result.Should().NotBe("{random}", "must not return only inner brace group");
            result.Should().NotBe("{Job}", "fallback must not be used when {{X}} is present");
        }
    }
}
