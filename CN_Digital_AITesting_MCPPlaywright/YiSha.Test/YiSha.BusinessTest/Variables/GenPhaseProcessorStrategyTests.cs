using NUnit.Framework;
using FluentAssertions;
using System.Collections.Generic;
using System.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright.VariableReplacement;

namespace YiSha.BusinessTest
{
    /// <summary>
    /// Direct-logic tests for GenPhaseProcessor.GenerateGenPhaseTestScript.
    /// Covers the 7 replacement strategies used to convert ResolvedValue back to OriginalValue.
    ///
    /// Strategies under test:
    ///   1. Direct match (ResolvedValue exact substring in script)
    ///   2. Quote-variant (Python ' vs " string literals)
    ///   3. Bare value (strip outer quote pair)
    ///   4. Core value (strip ALL leading/trailing quote chars)
    ///   5. Backslash-escaped quote match (\'foo\'-123)
    ///   6. Partial-escape match (foo\'-123 only right quote escaped)
    ///   7. Core partial-escape match (core value with partial escapes)
    ///
    /// Direct logic contract: input script + variable list → expected output script with OriginalValue restored.
    /// </summary>
    [TestFixture]
    public class GenPhaseProcessorStrategyTests
    {
        private GenPhaseProcessor _processor;

        [SetUp]
        public void SetUp()
        {
            _processor = new GenPhaseProcessor();
        }

        private static TestCaseVariableEntity MakeVar(
            string userVarName,
            string originalValue,
            string resolvedValue,
            int stepNo = 11)
        {
            return new TestCaseVariableEntity
            {
                UserVarName = userVarName,
                OriginalValue = originalValue,
                ResolvedValue = resolvedValue,
                step_no = stepNo,
                ContractType = YiSha.Enum.AIMCPPlaywright.VariableContractTypeEnum.Out
            };
        }

        // =====================================================================
        // SECTION 1: Strategy 1 — Direct match (ResolvedValue exact substring)
        // =====================================================================

        [Test]
        [Description("Strategy 1: ResolvedValue appears verbatim in script — direct Replace")]
        public void Strategy1_DirectMatch_ReplacesResolvedWithOriginal()
        {
            var script = "name = 'AutoProject_1781301563'\nprint(name)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "AutoProject_{timestamp}", "AutoProject_1781301563")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Contain("AutoProject_{timestamp}");
            result.Should().NotContain("AutoProject_1781301563");
        }

        [Test]
        [Description("Strategy 1: Multiple occurrences of same ResolvedValue — all replaced")]
        public void Strategy1_MultipleOccurrences_AllReplaced()
        {
            var script = "a = 'test_1781301563'\nb = 'test_1781301563'\nc = 'test_1781301563'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("TS", "test_{timestamp}", "test_1781301563")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Contain("test_{timestamp}");
            result.Split(new[] { "test_{timestamp}" }, System.StringSplitOptions.None).Length.Should().Be(4,
                "expected 3 occurrences → split returns 4 parts");
        }

        [Test]
        [Description("Strategy 1: Multiple variables — longer ResolvedValue replaced first to prevent partial match")]
        public void Strategy1_MultipleVars_LongerResolvedFirst()
        {
            var script = "long = 'AutoProject_1781301563'\nshort = '1781301563'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("Short", "{timestamp}", "1781301563"),
                MakeVar("Long", "AutoProject_{timestamp}", "AutoProject_1781301563")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            // Longer must be replaced first; shorter (timestamp) should still be replaced in 'short = ...'
            result.Should().Contain("AutoProject_{timestamp}");
            result.Should().Contain("short = '{timestamp}'");
        }

        // =====================================================================
        // SECTION 2: Strategy 2 — Quote-variant (Python ' vs ")
        // =====================================================================

        [Test]
        [Description("Strategy 2: ResolvedValue='foo' but script has \"foo\" — quote-variant match")]
        public void Strategy2_QuoteVariant_SingleInResolved_DoubleInScript()
        {
            var script = "name = \"AutoProject_1781301563\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_{timestamp}'}", "'AutoProject_1781301563'")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Contain("{'AutoProject_{timestamp}'}");
        }

        [Test]
        [Description("Strategy 2: ResolvedValue=\"foo\" but script has 'foo' — reverse quote-variant")]
        public void Strategy2_QuoteVariant_DoubleInResolved_SingleInScript()
        {
            var script = "name = 'TestProject_1781301563'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{\"TestProject_{timestamp}\"}", "\"TestProject_1781301563\"")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Contain("{\"TestProject_{timestamp}\"}");
        }

        // =====================================================================
        // SECTION 3: Strategy 3 — Bare value (strip outer quote pair)
        // =====================================================================

        [Test]
        [Description("Strategy 3: ResolvedValue='foo' but script has bare foo (no quotes) — strip quote pair")]
        public void Strategy3_BareValue_StripOuterQuotes()
        {
            // ResolvedValue has quotes but script doesn't — strip and match
            var script = "value = AutoTest_1781301563";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("V", "AutoTest_{timestamp}", "'AutoTest_1781301563'")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Contain("AutoTest_{timestamp}");
            result.Should().NotContain("AutoTest_1781301563");
        }

        // =====================================================================
        // SECTION 4: Strategy 4 — Core value (strip ALL leading/trailing quotes)
        // =====================================================================

        [Test]
        [Description("Strategy 4: ResolvedValue has trailing quote only — extract core value")]
        public void Strategy4_CoreValue_TrailingQuoteStripped()
        {
            // ResolvedValue = AutoTest-1781301563' (only trailing quote)
            // Core = AutoTest-1781301563
            var script = "value = 'AutoTest-1781301563'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("V", "AutoTest-{timestamp}", "AutoTest-1781301563'")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Contain("AutoTest-{timestamp}");
        }

        // =====================================================================
        // SECTION 5: Strategy 5 — Backslash-escaped quote match
        // =====================================================================

        [Test]
        [Description("Strategy 5: ResolvedValue='foo'-123, script has \\'foo\\'-123 — escaped match")]
        public void Strategy5_EscapedMatch_BackslashEscapedQuotes()
        {
            // Script with backslash-escaped quotes (e.g., inside JSON string literal)
            var script = "data = '{\"name\": \"\\'foo\\'-123\"}'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("V", "'foo'-{timestamp}", "'foo'-123")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            // OriginalValue restored somewhere in the result
            result.Should().Contain("'foo'-{timestamp}");
        }

        // =====================================================================
        // SECTION 6: Strategy 6 — Partial-escape match (only one quote escaped)
        // =====================================================================

        [Test]
        [Description("Strategy 6: Script has foo\\'-123 (only right quote escaped) — partial-escape match")]
        public void Strategy6_PartialEscapeMatch_RightQuoteOnlyEscaped()
        {
            // Scenario: LLM ate the left quote, only right quote is escaped
            // ResolvedValue = 'foo'-123, script has foo\'-123
            var script = "value = 'foo\\'-123'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("V", "'foo'-{timestamp}", "'foo'-123")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            // The OriginalValue should be restored
            result.Should().Contain("'foo'-{timestamp}");
        }

        // =====================================================================
        // SECTION 7: Edge cases — when no strategy matches
        // =====================================================================

        [Test]
        [Description("No match: ResolvedValue not in script — script unchanged")]
        public void NoMatch_ResolvedValueNotInScript_Unchanged()
        {
            var script = "name = 'some_other_value'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("V", "AutoTest_{timestamp}", "AutoTest_1781301563")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Be(script);
        }

        [Test]
        [Description("Empty script — returns empty")]
        public void EmptyScript_ReturnsEmpty()
        {
            var result = _processor.GenerateGenPhaseTestScript("", new List<TestCaseVariableEntity>());
            result.Should().Be("");
        }

        [Test]
        [Description("Null script — returns null")]
        public void NullScript_ReturnsNull()
        {
            var result = _processor.GenerateGenPhaseTestScript(null, new List<TestCaseVariableEntity>());
            result.Should().BeNull();
        }

        [Test]
        [Description("Null variables — script unchanged")]
        public void NullVariables_ScriptUnchanged()
        {
            var script = "name = 'value'";
            var result = _processor.GenerateGenPhaseTestScript(script, null);
            result.Should().Be(script);
        }

        [Test]
        [Description("Variable with null ResolvedValue — skipped, no crash")]
        public void VariableWithNullResolvedValue_SkippedNoCrash()
        {
            var script = "name = 'value'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("V", "AutoTest_{timestamp}", null)
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Be(script);
        }

        [Test]
        [Description("Variable with null OriginalValue — skipped, no crash")]
        public void VariableWithNullOriginalValue_SkippedNoCrash()
        {
            var script = "name = 'value_123'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("V", null, "value_123")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Be(script);
        }

        // =====================================================================
        // SECTION 8: Real-world scenarios — composite with builtin in OriginalValue
        // =====================================================================

        [Test]
        [Description("Real: OriginalValue={AutoJob-{random}}, ResolvedValue=AutoJob-697589, script has AutoJob-697589")]
        public void RealWorld_CompositeBuiltin_ReplacedCorrectly()
        {
            var script = "job_name = 'AutoJob-697589'\nprint(job_name)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("JobName", "{AutoJob-{random}}", "AutoJob-697589")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Contain("{AutoJob-{random}}");
            result.Should().NotContain("AutoJob-697589");
        }

        [Test]
        [Description("Real: OriginalValue with quoted builtin, ResolvedValue with matching quote")]
        public void RealWorld_QuotedBuiltin_ReplacedCorrectly()
        {
            // OriginalValue={'auto_job{datetime}'}, ResolvedValue='auto_job2026-07-20T10:00:00.000'
            var script = "job = \"'auto_job2026-07-20T10:00:00.000'\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("Job", "{'auto_job{datetime}'}", "'auto_job2026-07-20T10:00:00.000'")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Contain("{'auto_job{datetime}'}");
        }

        [Test]
        [Description("Real: Multiple variables in same script, each replaced independently")]
        public void RealWorld_MultipleVariables_AllReplaced()
        {
            var script = "a = 'AutoTest-1781301563'\nb = 'AutoJob-697589'\nc = 'job-2026-07-20'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "AutoTest-{timestamp}", "AutoTest-1781301563"),
                MakeVar("B", "AutoJob-{random}", "AutoJob-697589"),
                MakeVar("C", "job-{date}", "job-2026-07-20")
            };

            var result = _processor.GenerateGenPhaseTestScript(script, variables);

            result.Should().Contain("AutoTest-{timestamp}");
            result.Should().Contain("AutoJob-{random}");
            result.Should().Contain("job-{date}");
            result.Should().NotContain("AutoTest-1781301563");
            result.Should().NotContain("AutoJob-697589");
            result.Should().NotContain("job-2026-07-20");
        }
    }
}
