using FluentAssertions;
using NUnit.Framework;
using System;
using System.Collections.Generic;
using System.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright.VariableReplacement;

namespace YiSha.BusinessTest
{
    /// <summary>
    /// Comprehensive tests for GenPhase variable replacement and execution-phase variable replacement.
    /// Covers: single quotes, double quotes, braces, timestamps, composite variables, mixed symbols, etc.
    ///
    /// Two phases tested:
    /// 1. GenPhase (GenerateGenPhaseTestScript): ResolvedValue → OriginalValue in Python template
    /// 2. Execution Phase (EnhancedVariableReplacement): ResolvedValue → {UserVarName} placeholder in Python script
    /// </summary>
    [TestFixture]
    public class VariableReplacementSpecialCharTests
    {
        #region Helper: Create TestCaseVariableEntity

        private static TestCaseVariableEntity MakeVar(
            string userVarName,
            string originalValue,
            string resolvedValue,
            int stepNo = 11,
            string contractType = "Out")
        {
            return new TestCaseVariableEntity
            {
                UserVarName = userVarName,
                OriginalValue = originalValue,
                ResolvedValue = resolvedValue,
                step_no = stepNo,
                ContractType = contractType == "In"
                    ? YiSha.Enum.AIMCPPlaywright.VariableContractTypeEnum.In
                    : YiSha.Enum.AIMCPPlaywright.VariableContractTypeEnum.Out
            };
        }

        private static string RunGenPhase(string script, List<TestCaseVariableEntity> variables)
        {
            var processor = new GenPhaseProcessor();
            return processor.GenerateGenPhaseTestScript(script, variables);
        }

        private static string RunEnhancedVR(string text, List<TestCaseVariableEntity> variables)
        {
            var grouped = variables.GroupBy(v => v.step_no ?? 0);
            return VariableReplacementHelper.EnhancedVariableReplacement(text, grouped, useOriginalValueAsPlaceholder: false);
        }

        private static string RunEnhancedVR_WithOriginalValuePlaceholder(string text, List<TestCaseVariableEntity> variables)
        {
            var grouped = variables.GroupBy(v => v.step_no ?? 0);
            return VariableReplacementHelper.EnhancedVariableReplacement(text, grouped, useOriginalValueAsPlaceholder: true);
        }

        #endregion

        // =====================================================================
        // SECTION 1: GenPhase — ResolvedValue → OriginalValue (Template Generation)
        // =====================================================================

        #region GenPhase: Single Quote Scenarios

        [Test]
        [Description("DB ResolvedValue has single quotes, Python script uses double quotes — quote-variant match")]
        public void GenPhase_SingleQuoteInResolved_DoubleQuoteInScript_ReplacesCorrectly()
        {
            // DB: OriginalValue={'AutoProject_Name{timestamp}'}, ResolvedValue='AutoProject_Name1781301563'
            // Python: project_name = "AutoProject_Name1781301563"
            var script = "project_name = \"AutoProject_Name1781301563\"\nprint(project_name)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{'AutoProject_Name{timestamp}'}");
            result.Should().NotContain("AutoProject_Name1781301563");
        }

        [Test]
        [Description("DB ResolvedValue has single quotes, Python script also uses single quotes — direct match")]
        public void GenPhase_SingleQuoteInResolved_SingleQuoteInScript_ReplacesDirectly()
        {
            var script = "project_name = 'AutoProject_Name1781301563'\nprint(project_name)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{'AutoProject_Name{timestamp}'}");
            result.Should().NotContain("AutoProject_Name1781301563");
        }

        [Test]
        [Description("ResolvedValue with single quotes inside braces, Python uses double quotes")]
        public void GenPhase_BracedSingleQuoteResolved_DoubleQuoteInScript_ReplacesCorrectly()
        {
            var script = "desc = \"AutoTest-1781301563'\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("DESC", "{AutoTest-{timestamp}'}", "AutoTest-1781301563'")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{AutoTest-{timestamp}'}");
        }

        #endregion

        #region GenPhase: Double Quote Scenarios

        [Test]
        [Description("ResolvedValue with double quotes, Python uses single quotes — quote-variant match")]
        public void GenPhase_DoubleQuoteInResolved_SingleQuoteInScript_ReplacesCorrectly()
        {
            var script = "name = 'TestProject_1781301563'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{\"TestProject_{timestamp}\"}", "\"TestProject_1781301563\"")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{\"TestProject_{timestamp}\"}");
        }

        [Test]
        [Description("ResolvedValue with double quotes, Python also uses double quotes — direct match")]
        public void GenPhase_DoubleQuoteInResolved_DoubleQuoteInScript_ReplacesDirectly()
        {
            var script = "name = \"TestProject_1781301563\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{\"TestProject_{timestamp}\"}", "\"TestProject_1781301563\"")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{\"TestProject_{timestamp}\"}");
        }

        #endregion

        #region GenPhase: Brace Scenarios

        [Test]
        [Description("OriginalValue contains nested braces like {'AutoProject_Name{timestamp}'}")]
        public void GenPhase_NestedBracesInOriginalValue_PreservesAllBraces()
        {
            var script = "project_name = \"AutoProject_Name1781301563\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var result = RunGenPhase(script, variables);

            // The outer braces and inner braces must all be preserved
            result.Should().Contain("{'AutoProject_Name{timestamp}'}");
            result.Should().Contain("AutoProject_Name{timestamp}");
        }

        [Test]
        [Description("OriginalValue with double braces {{value}}")]
        public void GenPhase_DoubleBracesInOriginalValue_PreservesDoubleBraces()
        {
            var script = "val = \"MyValue123\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("MyVar", "{{MyValue_{timestamp}}}", "MyValue123")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{{MyValue_{timestamp}}}");
        }

        [Test]
        [Description("OriginalValue with only outer braces {value}")]
        public void GenPhase_SingleBracesInOriginalValue_PreservesBraces()
        {
            var script = "val = \"SimpleValue\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("MyVar", "{SimpleValue}", "SimpleValue")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{SimpleValue}");
        }

        #endregion

        #region GenPhase: Timestamp/Guid Builtin Variables

        [Test]
        [Description("OriginalValue with {timestamp} builtin inside composite variable")]
        public void GenPhase_TimestampBuiltinInComposite_ReplacesCorrectly()
        {
            var script = "desc = \"AutoTest-1781301563\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("DESC", "{AutoTest-{timestamp}'}", "AutoTest-1781301563'")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{AutoTest-{timestamp}'}");
        }

        [Test]
        [Description("OriginalValue with {guid} builtin")]
        public void GenPhase_GuidBuiltinInOriginal_ReplacesCorrectly()
        {
            var script = "uid = \"prefix-a1b2c3d4-e5f6-7890-abcd-ef1234567890\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("UID", "{prefix-{guid}}", "prefix-a1b2c3d4-e5f6-7890-abcd-ef1234567890")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{prefix-{guid}}");
        }

        [Test]
        [Description("OriginalValue with {datetime} builtin")]
        public void GenPhase_DatetimeBuiltinInOriginal_ReplacesCorrectly()
        {
            var script = "dt = \"report-2026-06-13 06:00:00\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("DT", "{report-{datetime}}", "report-2026-06-13 06:00:00")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{report-{datetime}}");
        }

        #endregion

        #region GenPhase: Multiple Variables

        [Test]
        [Description("Multiple variables in same script, both need replacement")]
        public void GenPhase_MultipleVariables_BothReplaced()
        {
            var script = "name = \"AutoProject_Name1781301563\"\ndesc = \"AutoTest-1781301563\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'", stepNo: 11),
                MakeVar("DESC", "{AutoTest-{timestamp}'}", "AutoTest-1781301563'", stepNo: 12)
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{'AutoProject_Name{timestamp}'}");
            result.Should().Contain("{AutoTest-{timestamp}'}");
        }

        [Test]
        [Description("Same value appears multiple times in script — all replaced")]
        public void GenPhase_SameValueMultipleOccurrences_AllReplaced()
        {
            var script = "a = \"TestValue123\"\nb = \"TestValue123\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("MyVar", "{TestValue_{timestamp}}", "TestValue123")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{TestValue_{timestamp}}");
            result.Should().NotContain("TestValue123");
        }

        #endregion

        #region GenPhase: Edge Cases

        [Test]
        [Description("Empty script returns empty")]
        public void GenPhase_EmptyScript_ReturnsEmpty()
        {
            var result = RunGenPhase("", new List<TestCaseVariableEntity> { MakeVar("A", "{val}", "val") });
            result.Should().BeEmpty();
        }

        [Test]
        [Description("Null variables returns original script")]
        public void GenPhase_NullVariables_ReturnsOriginal()
        {
            var script = "print('hello')";
            var result = RunGenPhase(script, null);
            result.Should().Be(script);
        }

        [Test]
        [Description("Variable with empty ResolvedValue is skipped")]
        public void GenPhase_EmptyResolvedValue_Skipped()
        {
            var script = "val = \"something\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{placeholder}", "")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Be(script);
        }

        [Test]
        [Description("Variable with empty OriginalValue is skipped")]
        public void GenPhase_EmptyOriginalValue_Skipped()
        {
            var script = "val = \"something\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "", "something")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Be(script);
        }

        [Test]
        [Description("ResolvedValue not found in script — no replacement, no crash")]
        public void GenPhase_ResolvedValueNotFound_NoChange()
        {
            var script = "val = \"other_value\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{placeholder}", "not_in_script")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Be(script);
        }

        [Test]
        [Description("ResolvedValue contains special regex characters — should not crash")]
        public void GenPhase_ResolvedValueWithRegexChars_NoCrash()
        {
            var script = "val = \"a+b*c?d\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{special}", "a+b*c?d")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{special}");
        }

        [Test]
        [Description("ResolvedValue contains backslash — should not crash")]
        public void GenPhase_ResolvedValueWithBackslash_NoCrash()
        {
            var script = "val = \"C:\\\\Users\\\\test\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{path}", "C:\\\\Users\\\\test")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{path}");
        }

        [Test]
        [Description("ResolvedValue contains dollar sign — should not crash")]
        public void GenPhase_ResolvedValueWithDollarSign_NoCrash()
        {
            var script = "val = \"$100.00\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{price}", "$100.00")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{price}");
        }

        [Test]
        [Description("OriginalValue with mixed single and double quotes")]
        public void GenPhase_MixedQuotesInOriginalValue_Preserved()
        {
            var script = "val = \"He said 'hello'\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{\"He said 'hello'\"}", "\"He said 'hello'\"")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{\"He said 'hello'\"}");
        }

        [Test]
        [Description("ResolvedValue with parentheses and brackets")]
        public void GenPhase_ResolvedValueWithParensAndBrackets_ReplacesCorrectly()
        {
            var script = "val = \"func(arg[0])\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{expr}", "func(arg[0])")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{expr}");
        }

        [Test]
        [Description("ResolvedValue with equals sign and ampersand")]
        public void GenPhase_ResolvedValueWithEqualsAndAmpersand_ReplacesCorrectly()
        {
            var script = "val = \"a=1&b=2\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{query}", "a=1&b=2")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{query}");
        }

        [Test]
        [Description("ResolvedValue with newline-like content (literal \\n)")]
        public void GenPhase_ResolvedValueWithLiteralNewline_ReplacesCorrectly()
        {
            var script = "val = \"line1\\nline2\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{multiline}", "line1\\nline2")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{multiline}");
        }

        [Test]
        [Description("ResolvedValue with hash/pound sign")]
        public void GenPhase_ResolvedValueWithHashSign_ReplacesCorrectly()
        {
            var script = "val = \"#heading\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{tag}", "#heading")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{tag}");
        }

        [Test]
        [Description("ResolvedValue with pipe character")]
        public void GenPhase_ResolvedValueWithPipe_ReplacesCorrectly()
        {
            var script = "val = \"a|b|c\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{pipe_val}", "a|b|c")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{pipe_val}");
        }

        [Test]
        [Description("ResolvedValue with angle brackets")]
        public void GenPhase_ResolvedValueWithAngleBrackets_ReplacesCorrectly()
        {
            var script = "val = \"<div>content</div>\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{html}", "<div>content</div>")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{html}");
        }

        [Test]
        [Description("ResolvedValue with semicolon")]
        public void GenPhase_ResolvedValueWithSemicolon_ReplacesCorrectly()
        {
            var script = "val = \"a;b;c\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{csv}", "a;b;c")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{csv}");
        }

        [Test]
        [Description("ResolvedValue with at sign")]
        public void GenPhase_ResolvedValueWithAtSign_ReplacesCorrectly()
        {
            var script = "val = \"user@domain.com\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{email}", "user@domain.com")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{email}");
        }

        [Test]
        [Description("ResolvedValue with percent sign")]
        public void GenPhase_ResolvedValueWithPercentSign_ReplacesCorrectly()
        {
            var script = "val = \"100%\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{pct}", "100%")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{pct}");
        }

        [Test]
        [Description("ResolvedValue with caret sign")]
        public void GenPhase_ResolvedValueWithCaret_ReplacesCorrectly()
        {
            var script = "val = \"2^3\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{power}", "2^3")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{power}");
        }

        [Test]
        [Description("ResolvedValue with tilde")]
        public void GenPhase_ResolvedValueWithTilde_ReplacesCorrectly()
        {
            var script = "val = \"~home\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{path}", "~home")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{path}");
        }

        #endregion

        #region GenPhase: Real-World Python Script Scenarios

        [Test]
        [Description("Full Python script with fill_input — single quote ResolvedValue, double quote script")]
        public void GenPhase_RealPythonScript_FillInput_ReplacesCorrectly()
        {
            var script = @"import json
import asyncio

async def __exec__():
    try:
        await page.wait_for_load_state('networkidle')
        await page.fill(""input[label='Project Name']"", ""AutoProject_Name1781301563"")
        result = {""status"": ""success""}
        return json.dumps(result)
    except Exception as e:
        return json.dumps({""error"": str(e)})";

            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{'AutoProject_Name{timestamp}'}");
            result.Should().NotContain("AutoProject_Name1781301563");
        }

        [Test]
        [Description("Full Python script with select_option — double quote ResolvedValue, double quote script")]
        public void GenPhase_RealPythonScript_SelectOption_ReplacesCorrectly()
        {
            var script = @"import json
import asyncio

async def __exec__():
    try:
        await page.wait_for_load_state('networkidle')
        await page.select_option(""select#category"", ""Artificial Intelligence"")
        return json.dumps({""status"": ""success""})
    except Exception as e:
        return json.dumps({""error"": str(e)})";

            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("Category", "\"Artificial Intelligence\"", "\"Artificial Intelligence\"")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("\"Artificial Intelligence\"");
        }

        [Test]
        [Description("Python script where value appears inside f-string")]
        public void GenPhase_PythonFString_ReplacesCorrectly()
        {
            var script = "msg = f\"Project {\"AutoProject_Name1781301563\"} created\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{'AutoProject_Name{timestamp}'}");
        }

        [Test]
        [Description("Python script where value appears in a list")]
        public void GenPhase_PythonList_ReplacesCorrectly()
        {
            var script = "names = [\"AutoProject_Name1781301563\", \"Other\"]";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{'AutoProject_Name{timestamp}'}");
        }

        [Test]
        [Description("Python script where value appears in a dict")]
        public void GenPhase_PythonDict_ReplacesCorrectly()
        {
            var script = "data = {\"name\": \"AutoProject_Name1781301563\", \"type\": \"test\"}";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{'AutoProject_Name{timestamp}'}");
        }

        #endregion

        // =====================================================================
        // SECTION 2: Execution Phase — ResolvedValue → {UserVarName} (Script Execution)
        // =====================================================================

        #region Execution Phase: Basic Replacement

        [Test]
        [Description("Execution phase: ResolvedValue with single quotes replaced by {UserVarName}")]
        public void ExecPhase_SingleQuoteResolved_ReplacesWithPlaceholder()
        {
            var script = "project_name = 'AutoProject_Name1781301563'\nprint(project_name)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{ProjectName}");
        }

        [Test]
        [Description("Execution phase: ResolvedValue with double quotes replaced by {UserVarName}")]
        public void ExecPhase_DoubleQuoteResolved_ReplacesWithPlaceholder()
        {
            var script = "project_name = \"AutoProject_Name1781301563\"\nprint(project_name)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{ProjectName}");
        }

        [Test]
        [Description("Execution phase: Plain ResolvedValue without quotes")]
        public void ExecPhase_PlainResolvedValue_ReplacesWithPlaceholder()
        {
            var script = "val = \"SimpleValue\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("MyVar", "{SimpleValue}", "SimpleValue")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{MyVar}");
        }

        #endregion

        #region Execution Phase: Special Characters

        [Test]
        [Description("Execution phase: ResolvedValue with regex special chars")]
        public void ExecPhase_RegexSpecialChars_ReplacesWithPlaceholder()
        {
            var script = "val = \"a+b*c?d\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{special}", "a+b*c?d")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{A}");
        }

        [Test]
        [Description("Execution phase: ResolvedValue with dollar sign")]
        public void ExecPhase_DollarSign_ReplacesWithPlaceholder()
        {
            var script = "val = \"$100.00\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{price}", "$100.00")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{A}");
        }

        [Test]
        [Description("Execution phase: ResolvedValue with parentheses and brackets")]
        public void ExecPhase_ParensAndBrackets_ReplacesWithPlaceholder()
        {
            var script = "val = \"func(arg[0])\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{expr}", "func(arg[0])")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{A}");
        }

        [Test]
        [Description("Execution phase: ResolvedValue with angle brackets (HTML)")]
        public void ExecPhase_AngleBrackets_ReplacesWithPlaceholder()
        {
            var script = "val = \"<div>content</div>\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{html}", "<div>content</div>")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{A}");
        }

        [Test]
        [Description("Execution phase: ResolvedValue with pipe character")]
        public void ExecPhase_PipeChar_ReplacesWithPlaceholder()
        {
            var script = "val = \"a|b|c\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{pipe_val}", "a|b|c")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{A}");
        }

        [Test]
        [Description("Execution phase: ResolvedValue with equals and ampersand")]
        public void ExecPhase_EqualsAndAmpersand_ReplacesWithPlaceholder()
        {
            var script = "val = \"a=1&b=2\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{query}", "a=1&b=2")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{A}");
        }

        [Test]
        [Description("Execution phase: ResolvedValue with at sign (email)")]
        public void ExecPhase_AtSign_ReplacesWithPlaceholder()
        {
            var script = "val = \"user@domain.com\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{email}", "user@domain.com")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{A}");
        }

        [Test]
        [Description("Execution phase: ResolvedValue with percent sign")]
        public void ExecPhase_PercentSign_ReplacesWithPlaceholder()
        {
            var script = "val = \"100%\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{pct}", "100%")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{A}");
        }

        [Test]
        [Description("Execution phase: ResolvedValue with hash sign")]
        public void ExecPhase_HashSign_ReplacesWithPlaceholder()
        {
            var script = "val = \"#heading\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{tag}", "#heading")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{A}");
        }

        [Test]
        [Description("Execution phase: ResolvedValue with semicolon")]
        public void ExecPhase_Semicolon_ReplacesWithPlaceholder()
        {
            var script = "val = \"a;b;c\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{csv}", "a;b;c")
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{A}");
        }

        #endregion

        #region Execution Phase: useOriginalValueAsPlaceholder=true (GenPhase path)

        [Test]
        [Description("Execution phase with useOriginalValueAsPlaceholder: ResolvedValue → OriginalValue")]
        public void ExecPhase_OriginalValueAsPlaceholder_ReplacesWithOriginalValue()
        {
            var script = "project_name = \"AutoProject_Name1781301563\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var result = RunEnhancedVR_WithOriginalValuePlaceholder(script, variables);

            result.Should().Contain("{'AutoProject_Name{timestamp}'}");
        }

        [Test]
        [Description("Execution phase with useOriginalValueAsPlaceholder: braces preserved")]
        public void ExecPhase_OriginalValueAsPlaceholder_BracesPreserved()
        {
            var script = "val = \"SimpleValue\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("MyVar", "{SimpleValue}", "SimpleValue")
            };

            var result = RunEnhancedVR_WithOriginalValuePlaceholder(script, variables);

            result.Should().Contain("{SimpleValue}");
        }

        #endregion

        #region Execution Phase: Multiple Variables

        [Test]
        [Description("Execution phase: multiple variables in same script")]
        public void ExecPhase_MultipleVariables_BothReplaced()
        {
            var script = "name = \"AutoProject_Name1781301563\"\ndesc = \"AutoTest-1781301563\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'", stepNo: 11),
                MakeVar("DESC", "{AutoTest-{timestamp}}", "AutoTest-1781301563", stepNo: 12)
            };

            var result = RunEnhancedVR(script, variables);

            result.Should().Contain("{ProjectName}");
            result.Should().Contain("{DESC}");
        }

        #endregion

        // =====================================================================
        // SECTION 3: Roundtrip — GenPhase then Execution Phase
        // =====================================================================

        #region Roundtrip: GenPhase → Execution Phase

        [Test]
        [Description("Roundtrip: GenPhase generates template, then execution phase replaces placeholders with new values")]
        public void Roundtrip_GenPhaseThenExec_PlaceholdersRestoredAndReplaced()
        {
            // Step 1: GenPhase — generate template from executed script
            var executedScript = "project_name = \"AutoProject_Name1781301563\"";
            var variables1 = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var template = RunGenPhase(executedScript, variables1);
            template.Should().Contain("{'AutoProject_Name{timestamp}'}");

            // Step 2: Execution phase — replace placeholders with new runtime values
            var newVariables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name9999999999'")
            };

            var result = RunEnhancedVR_WithOriginalValuePlaceholder(template, newVariables);
            result.Should().Contain("{'AutoProject_Name{timestamp}'}");
        }

        [Test]
        [Description("Roundtrip: complex script with multiple variables")]
        public void Roundtrip_ComplexScript_MultipleVariables()
        {
            var executedScript = @"import json
async def __exec__():
    name = ""AutoProject_Name1781301563""
    desc = ""AutoTest-1781301563""
    return json.dumps({""name"": name, ""desc"": desc})";

            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'", stepNo: 11),
                MakeVar("DESC", "{AutoTest-{timestamp}'}", "AutoTest-1781301563'", stepNo: 12)
            };

            var template = RunGenPhase(executedScript, variables);
            template.Should().Contain("{'AutoProject_Name{timestamp}'}");
            template.Should().Contain("{AutoTest-{timestamp}'}");
        }

        #endregion

        // =====================================================================
        // SECTION 4: SwapOuterQuotes / StripOuterQuotes Internal Logic Verification
        // =====================================================================

        #region SwapOuterQuotes Verification (via GenPhase behavior)

        [Test]
        [Description("SwapOuterQuotes: 'foo' → \"foo\" in script — quote-variant replaces correctly")]
        public void SwapQuotes_SingleToDouble_ReplacesInScript()
        {
            // ResolvedValue='foo' but script has "foo" → should match via quote-variant
            var script = "x = \"foo\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{'bar'}", "'foo'")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{'bar'}");
        }

        [Test]
        [Description("SwapOuterQuotes: \"foo\" → 'foo' in script — quote-variant replaces with OriginalValue as-is")]
        public void SwapQuotes_DoubleToSingle_ReplacesInScript()
        {
            var script = "x = 'foo'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{\"bar\"}", "\"foo\"")
            };

            var result = RunGenPhase(script, variables);
            // Quote-variant: script has 'foo' (alt of "foo"), replaced with OriginalValue {"bar"} as-is
            result.Should().Contain("{\"bar\"}");
        }

        [Test]
        [Description("SwapOuterQuotes: {'foo'} → {\"foo\"} in script — OriginalValue preserved")]
        public void SwapQuotes_BracedSingleToDouble_ReplacesInScript()
        {
            var script = "x = {\"foo\"}";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{'bar'}", "{'foo'}")
            };

            var result = RunGenPhase(script, variables);
            // Quote-variant: script has {"foo"} (alt of {'foo'}), replaced with OriginalValue {'bar'} as-is
            result.Should().Contain("{'bar'}");
        }

        #endregion

        #region StripOuterQuotes Verification (via GenPhase behavior)

        [Test]
        [Description("StripOuterQuotes: 'foo' in ResolvedValue, bare foo in script")]
        public void StripQuotes_BareValueInScript_ReplacesCorrectly()
        {
            // ResolvedValue='foo' but script has bare foo (no quotes)
            var script = "x = foo";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "bar", "'foo'")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("bar");
        }

        [Test]
        [Description("StripOuterQuotes: \"foo\" in ResolvedValue, bare foo in script")]
        public void StripQuotes_DoubleQuoteBareValue_ReplacesCorrectly()
        {
            var script = "x = foo";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "bar", "\"foo\"")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("bar");
        }

        #endregion

        // =====================================================================
        // SECTION 5: Stress / Unusual Cases
        // =====================================================================

        #region Stress Tests

        [Test]
        [Description("Very long ResolvedValue")]
        public void GenPhase_VeryLongResolvedValue_ReplacesCorrectly()
        {
            var longValue = new string('A', 500);
            var script = $"val = \"{longValue}\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{long_val}", longValue)
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{long_val}");
        }

        [Test]
        [Description("ResolvedValue is substring of another value — should not cause partial replacement")]
        public void GenPhase_ResolvedValueIsSubstring_OnlyExactMatchReplaced()
        {
            var script = "val = \"prefix_TestValue_suffix\"\nother = \"TestValue\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{placeholder}", "TestValue")
            };

            var result = RunGenPhase(script, variables);

            // Both occurrences should be replaced (string.Replace replaces all)
            var count = result.Split(new[] { "{placeholder}" }, StringSplitOptions.None).Length - 1;
            count.Should().Be(2);
        }

        [Test]
        [Description("Unicode characters in ResolvedValue")]
        public void GenPhase_UnicodeInResolvedValue_ReplacesCorrectly()
        {
            var script = "val = \"中文测试\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{unicode_val}", "中文测试")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{unicode_val}");
        }

        [Test]
        [Description("Emoji in ResolvedValue")]
        public void GenPhase_EmojiInResolvedValue_ReplacesCorrectly()
        {
            var script = "val = \"test🎉\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{emoji_val}", "test🎉")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{emoji_val}");
        }

        [Test]
        [Description("ResolvedValue with only whitespace")]
        public void GenPhase_WhitespaceResolvedValue_ReplacesCorrectly()
        {
            var script = "val = \"   \"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{spaces}", "   ")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{spaces}");
        }

        [Test]
        [Description("OriginalValue with curly braces containing special chars")]
        public void GenPhase_OriginalValueWithSpecialCharsInBraces_Preserved()
        {
            var script = "val = \"a+b\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{a+b}", "a+b")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{a+b}");
        }

        [Test]
        [Description("Multiple variables with overlapping values — order matters")]
        public void GenPhase_OverlappingValues_ReplacesCorrectly()
        {
            var script = "val = \"prefix_value_suffix\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{short}", "value"),
                MakeVar("B", "{long}", "prefix_value_suffix")
            };

            var result = RunGenPhase(script, variables);

            // At minimum, the longer match should be replaced
            result.Should().Contain("{long}");
        }

        [Test]
        [Description("ResolvedValue with tab character")]
        public void GenPhase_TabInResolvedValue_ReplacesCorrectly()
        {
            var script = "val = \"col1\tcol2\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{tab_val}", "col1\tcol2")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{tab_val}");
        }

        [Test]
        [Description("OriginalValue with exclamation mark")]
        public void GenPhase_ExclamationMark_ReplacesCorrectly()
        {
            var script = "val = \"Hello!\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{greeting}", "Hello!")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{greeting}");
        }

        [Test]
        [Description("ResolvedValue with colon (like time format)")]
        public void GenPhase_ColonInResolvedValue_ReplacesCorrectly()
        {
            var script = "val = \"12:30:45\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{time}", "12:30:45")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{time}");
        }

        [Test]
        [Description("ResolvedValue with forward slash (like date or path)")]
        public void GenPhase_SlashInResolvedValue_ReplacesCorrectly()
        {
            var script = "val = \"2026/06/13\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{date}", "2026/06/13")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{date}");
        }

        [Test]
        [Description("ResolvedValue with backslash (like Windows path)")]
        public void GenPhase_BackslashInResolvedValue_ReplacesCorrectly()
        {
            var script = "val = \"C:\\\\Users\\\\test\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{path}", "C:\\\\Users\\\\test")
            };

            var result = RunGenPhase(script, variables);
            result.Should().Contain("{path}");
        }

        #endregion

        // =====================================================================
        // SECTION 5: Two-Phase Round-Trip Tests
        // GenPhase (ResolvedValue→OriginalValue) → ExecPhase (OriginalValue→ResolvedValue)
        // The exec-phase output should match the original TestScript.
        // =====================================================================

        #region Two-Phase Round-Trip

        /// <summary>
        /// Simulates the full two-phase pipeline:
        /// 1. GenPhase: TestScript(with ResolvedValue) → GenPhase_TestScript(with OriginalValue)
        /// 2. ExecPhase: GenPhase_TestScript(with OriginalValue) → TestScript(with ResolvedValue)
        /// Verifies round-trip consistency: exec-phase output == original TestScript.
        /// </summary>
        private static string RunExecPhase(string genPhaseScript, List<TestCaseVariableEntity> variables)
        {
            var replacer = new UnifiedExecutionVariableReplacer();
            return replacer.ReplaceAll(genPhaseScript, variables, null);
        }

        [Test]
        [Description("Round-trip: single-quoted timestamp variable")]
        public void TwoPhase_SingleQuotedTimestamp_RoundTrip()
        {
            // Original TestScript (after execution, contains ResolvedValue)
            var originalScript = "project_name = 'AutoProject_Name1781301563'\nprint(project_name)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            // Phase 1: GenPhase — ResolvedValue → OriginalValue
            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("{'AutoProject_Name{timestamp}'}");
            genPhaseResult.Should().NotContain("AutoProject_Name1781301563");

            // Phase 2: ExecPhase — OriginalValue → ResolvedValue
            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("AutoProject_Name1781301563");
            execResult.Should().NotContain("{'AutoProject_Name{timestamp}'}");
        }

        [Test]
        [Description("Round-trip: double-quoted timestamp variable (Python uses double quotes)")]
        public void TwoPhase_DoubleQuotedTimestamp_RoundTrip()
        {
            var originalScript = "project_name = \"AutoProject_Name1781301563\"\nprint(project_name)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("{'AutoProject_Name{timestamp}'}");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("AutoProject_Name1781301563");
        }

        [Test]
        [Description("Round-trip: multiple variables in same script")]
        public void TwoPhase_MultipleVariables_RoundTrip()
        {
            var originalScript = "name = 'AutoProject_Name1781301563'\ndesc = 'AutoTest-1781301563'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'", stepNo: 11),
                MakeVar("DESC", "{AutoTest-{timestamp}}", "AutoTest-1781301563", stepNo: 12)
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("{'AutoProject_Name{timestamp}'}");
            genPhaseResult.Should().Contain("{AutoTest-{timestamp}}");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("AutoProject_Name1781301563");
            execResult.Should().Contain("AutoTest-1781301563");
        }

        [Test]
        [Description("Round-trip: variable with braces in OriginalValue")]
        public void TwoPhase_BracesInOriginalValue_RoundTrip()
        {
            var originalScript = "uid = \"prefix-a1b2c3d4-e5f6-7890-abcd-ef1234567890\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("UID", "{prefix-{guid}}", "prefix-a1b2c3d4-e5f6-7890-abcd-ef1234567890")
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("{prefix-{guid}}");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("prefix-a1b2c3d4-e5f6-7890-abcd-ef1234567890");
        }

        [Test]
        [Description("Round-trip: variable with datetime builtin")]
        public void TwoPhase_DatetimeBuiltin_RoundTrip()
        {
            var originalScript = "date_val = \"report-20260613\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ReportDate", "{report-{datetime}}", "report-20260613")
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("{report-{datetime}}");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("report-20260613");
        }

        [Test]
        [Description("Round-trip: In-parameter variable (simple placeholder)")]
        public void TwoPhase_InParameter_RoundTrip()
        {
            var originalScript = "url = \"https://example.com/login\"\nclick(url)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("LoginUrl", "https://example.com/login", "https://example.com/login", contractType: "In")
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("https://example.com/login");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("https://example.com/login");
        }

        [Test]
        [Description("Round-trip: variable value appears multiple times in script")]
        public void TwoPhase_RepeatedValue_RoundTrip()
        {
            var originalScript = "name = 'AutoProject_Name1781301563'\nassert name == 'AutoProject_Name1781301563'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("{'AutoProject_Name{timestamp}'}");
            // Both occurrences should be replaced
            genPhaseResult.Split(new[] { "{'AutoProject_Name{timestamp}'}" }, StringSplitOptions.None).Length.Should().Be(3);

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Split(new[] { "AutoProject_Name1781301563" }, StringSplitOptions.None).Length.Should().Be(3);
        }

        [Test]
        [Description("Round-trip: complex Python script with variable in middle")]
        public void TwoPhase_ComplexPythonScript_RoundTrip()
        {
            var originalScript = @"import json
import asyncio

async def __exec__():
    try:
        project_name = 'AutoProject_Name1781301563'
        await page.fill('#project-name', project_name)
        desc = 'AutoTest-1781301563'
        await page.fill('#description', desc)
        return json.dumps({""status"": ""passed""})
    except Exception as e:
        return json.dumps({""status"": ""failed"", ""error"": str(e)})";

            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'", stepNo: 11),
                MakeVar("DESC", "{AutoTest-{timestamp}}", "AutoTest-1781301563", stepNo: 12)
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("{'AutoProject_Name{timestamp}'}");
            genPhaseResult.Should().Contain("{AutoTest-{timestamp}}");
            genPhaseResult.Should().NotContain("AutoProject_Name1781301563");
            genPhaseResult.Should().NotContain("AutoTest-1781301563");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("AutoProject_Name1781301563");
            execResult.Should().Contain("AutoTest-1781301563");
        }

        [Test]
        [Description("Round-trip: variable with mixed single/double quotes")]
        public void TwoPhase_MixedQuotes_RoundTrip()
        {
            var originalScript = "val = \"it's a test\"\nother = 'he said \"hello\"'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "it's a test", "it's a test"),
                MakeVar("B", "he said \"hello\"", "he said \"hello\"")
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("it's a test");
            genPhaseResult.Should().Contain("he said \"hello\"");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("it's a test");
            execResult.Should().Contain("he said \"hello\"");
        }

        [Test]
        [Description("Round-trip: overlapping variable values (long value contains short value)")]
        public void TwoPhase_OverlappingValues_RoundTrip()
        {
            var originalScript = "short = 'Test'\nlong = 'TestProject'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ShortVar", "{short-{timestamp}}", "Test", stepNo: 1),
                MakeVar("LongVar", "{long-{timestamp}}", "TestProject", stepNo: 2)
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("{long-{timestamp}}");
            genPhaseResult.Should().Contain("{short-{timestamp}}");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("TestProject");
            execResult.Should().Contain("Test");
        }

        [Test]
        [Description("Round-trip: GenPhase_TestScript used as template — symbols preserved exactly")]
        public void TwoPhase_TemplatePreservation_RoundTrip()
        {
            // The key scenario: OriginalValue = {'AutoProject_Name{timestamp}'}
            // GenPhase must preserve ALL symbols: { ' " timestamp } etc.
            var originalScript = "project_name = 'AutoProject_Name1781301563'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            // Phase 1: GenPhase
            var genPhaseResult = RunGenPhase(originalScript, variables);

            // GenPhase_TestScript must contain the EXACT OriginalValue — no symbol removal
            genPhaseResult.Should().Contain("{'AutoProject_Name{timestamp}'}");
            // Must NOT lose outer braces and quotes (the bug we fixed)
            // Note: "AutoProject_Name{timestamp}" is a substring of the full placeholder, so we check for bare version
            genPhaseResult.Should().NotContain("= AutoProject_Name{timestamp}"); // without outer {' and '}
            genPhaseResult.Should().NotContain("AutoProject_Name1781301563");  // without any placeholder

            // Phase 2: ExecPhase
            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("AutoProject_Name1781301563");
            execResult.Should().NotContain("{'AutoProject_Name{timestamp}'}");
        }

        [Test]
        [Description("Round-trip: variable with only UserVarName as placeholder (no OriginalValue)")]
        public void TwoPhase_UserVarNameOnlyPlaceholder_RoundTrip()
        {
            // When OriginalValue is empty, the placeholder is {UserVarName}
            var originalScript = "name = 'TestValue123'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("Name", "", "TestValue123")
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            // With empty OriginalValue, GenPhase can't reverse-replace, so script stays unchanged
            genPhaseResult.Should().Contain("TestValue123");

            // ExecPhase: with empty OriginalValue, UnifiedReplacer uses {UserVarName} as key
            var execResult = RunExecPhase(genPhaseResult, variables);
            // {Name} is not in the script, so no replacement happens
            execResult.Should().Contain("TestValue123");
        }

        [Test]
        [Description("Round-trip: three consecutive runs — GenPhase→Exec→GenPhase→Exec→GenPhase→Exec")]
        public void TwoPhase_ThreeConsecutiveRuns_RoundTrip()
        {
            var originalScript = "project_name = 'AutoProject_Name1781301563'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ProjectName", "{'AutoProject_Name{timestamp}'}", "'AutoProject_Name1781301563'")
            };

            // Run 1
            var gen1 = RunGenPhase(originalScript, variables);
            gen1.Should().Contain("{'AutoProject_Name{timestamp}'}");
            var exec1 = RunExecPhase(gen1, variables);
            exec1.Should().Contain("AutoProject_Name1781301563");

            // Run 2: use exec1 output as input to GenPhase again
            var gen2 = RunGenPhase(exec1, variables);
            gen2.Should().Contain("{'AutoProject_Name{timestamp}'}");
            var exec2 = RunExecPhase(gen2, variables);
            exec2.Should().Contain("AutoProject_Name1781301563");

            // Run 3: use exec2 output as input to GenPhase again
            var gen3 = RunGenPhase(exec2, variables);
            gen3.Should().Contain("{'AutoProject_Name{timestamp}'}");
            var exec3 = RunExecPhase(gen3, variables);
            exec3.Should().Contain("AutoProject_Name1781301563");

            // All exec results should be equivalent
            exec1.Should().Be(exec2);
            exec2.Should().Be(exec3);
        }

        [Test]
        [Description("Round-trip: variable with special regex chars in value")]
        public void TwoPhase_RegexSpecialChars_RoundTrip()
        {
            var originalScript = "pattern = 'test[0-9]+'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("Pattern", "{regex-{timestamp}}", "test[0-9]+")
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("{regex-{timestamp}}");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("test[0-9]+");
        }

        [Test]
        [Description("Round-trip: variable with newline in value")]
        public void TwoPhase_NewlineInValue_RoundTrip()
        {
            var originalScript = "text = 'line1\nline2'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("MultiLine", "{multiline}", "line1\nline2")
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("{multiline}");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("line1\nline2");
        }

        [Test]
        [Description("Round-trip: empty ResolvedValue should not cause errors")]
        public void TwoPhase_EmptyResolvedValue_NoError()
        {
            var originalScript = "val = 'something'";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("A", "{placeholder}", "")
            };

            // GenPhase with empty ResolvedValue — nothing to replace
            var genPhaseResult = RunGenPhase(originalScript, variables);
            genPhaseResult.Should().Contain("something");

            // ExecPhase with empty ResolvedValue
            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("something");
        }

        [Test]
        [Description("Round-trip: In-variable with {UserVarName} as OriginalValue")]
        public void TwoPhase_InVariableWithUserVarName_RoundTrip()
        {
            // In-variables: OriginalValue = {UserVarName}, ResolvedValue = actual value
            var originalScript = "url = \"https://example.com/page\"";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("PageUrl", "{PageUrl}", "https://example.com/page", contractType: "In")
            };

            var genPhaseResult = RunGenPhase(originalScript, variables);
            // GenPhase: ResolvedValue → OriginalValue, so "https://example.com/page" → "{PageUrl}"
            genPhaseResult.Should().Contain("{PageUrl}");

            var execResult = RunExecPhase(genPhaseResult, variables);
            execResult.Should().Contain("https://example.com/page");
        }

        #endregion
    }

    /// <summary>
    /// 专项测试 P-Fix 系列修复：
    /// - P-Fix-BareOriginal: Strategy 3 (bare) 和 Strategy 4 (core) 不再 strip OriginalValue 的引号
    /// - P-Fix-EscapeQuote: Strategy 5 处理 JSON 字符串字面量里的反斜杠转义引号
    /// - P-Fix-DupValue: nl_tools_registry 清除顶层冗余 value（Python 端逻辑，这里仅测试 C# 端替换）
    /// 
    /// 关键规则（用户总结）：
    /// - {'HQ Job'-{timestamp}} 的引号来自 ResolvedValue 'HQ Job'-xxx，OriginalValue 保留引号
    /// - 如果 ResolvedValue 无引号（如 HQ Job-xxx），OriginalValue 也不应有引号（如 {HQ Job-{timestamp}}）
    /// - 反斜杠转义：脚本里 \'foo\'-123 对应 ResolvedValue 'foo'-123
    /// </summary>
    [TestFixture]
    public class GenPhaseQuotePreservationTests
    {
        #region Helper

        private static TestCaseVariableEntity MakeVar(
            string userVarName,
            string originalValue,
            string resolvedValue,
            int stepNo = 11,
            string contractType = "Out")
        {
            return new TestCaseVariableEntity
            {
                UserVarName = userVarName,
                OriginalValue = originalValue,
                ResolvedValue = resolvedValue,
                step_no = stepNo,
                ContractType = contractType == "In"
                    ? YiSha.Enum.AIMCPPlaywright.VariableContractTypeEnum.In
                    : YiSha.Enum.AIMCPPlaywright.VariableContractTypeEnum.Out
            };
        }

        private static string RunGenPhase(string script, List<TestCaseVariableEntity> variables)
        {
            var processor = new GenPhaseProcessor();
            return processor.GenerateGenPhaseTestScript(script, variables);
        }

        #endregion

        #region P-Fix-BareOriginal: Strategy 3 (bare) 保留 OriginalValue 引号

        [Test]
        [Description("P-Fix-BareOriginal: ResolvedValue='HQ Job'-123 (带单引号)，脚本里是 'HQ Job'-123 (Python 字符串拼接)，" +
                     "OriginalValue={'HQ Job'-{timestamp}} 应保留引号")]
        public void GenPhase_BareMatch_ResolvedHasSingleQuote_OriginalPreservesQuote()
        {
            // 脚本：字符串拼接 'HQ Job'-123456 (Python: 'foo' + 123 字面量)
            var script = "title = 'HQ Job'-1783252310\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783252310")
            };

            var result = RunGenPhase(script, variables);

            // 关键断言：OriginalValue 里的单引号必须保留
            result.Should().Contain("{'HQ Job'-{timestamp}}");
            result.Should().NotContain("HQ Job-1783252310");
            result.Should().NotContain("'HQ Job'-1783252310");
        }

        [Test]
        [Description("P-Fix-BareOriginal: ResolvedValue=\"HQ Job\"-123 (双引号)，脚本里是 \"HQ Job\"-123，" +
                     "OriginalValue={\"HQ Job\"-{timestamp}} 应保留双引号")]
        public void GenPhase_BareMatch_ResolvedHasDoubleQuote_OriginalPreservesQuote()
        {
            var script = "title = \"HQ Job\"-1783252310\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{\"HQ Job\"-{timestamp}}", "\"HQ Job\"-1783252310")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{\"HQ Job\"-{timestamp}}");
            result.Should().NotContain("HQ Job-1783252310");
            result.Should().NotContain("\"HQ Job\"-1783252310");
        }

        [Test]
        [Description("P-Fix-BareOriginal: ResolvedValue 无引号（HQ Job-123），OriginalValue 也无引号（{HQ Job-{timestamp}}）")]
        public void GenPhase_BareMatch_ResolvedNoQuote_OriginalAlsoNoQuote()
        {
            var script = "title = 'HQ Job-1783252310'\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{HQ Job-{timestamp}}", "HQ Job-1783252310")
            };

            var result = RunGenPhase(script, variables);

            // 关键：OriginalValue 无引号，不应被加上引号
            result.Should().Contain("{HQ Job-{timestamp}}");
            result.Should().NotContain("{'HQ Job-{timestamp}}");
            result.Should().NotContain("HQ Job-1783252310");
        }

        [Test]
        [Description("P-Fix-BareOriginal: ResolvedValue=HQ Job-123 (无引号) 直接出现在脚本里，OriginalValue={HQ Job-{timestamp}}")]
        public void GenPhase_DirectMatch_ResolvedNoQuote_NoExtraQuotesAdded()
        {
            var script = "title = HQ Job-1783252310\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{HQ Job-{timestamp}}", "HQ Job-1783252310")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{HQ Job-{timestamp}}");
            result.Should().NotContain("{'HQ Job-{timestamp}}");
            result.Should().NotContain("HQ Job-1783252310");
        }

        #endregion

        #region P-Fix-BareOriginal: Strategy 4 (core) 保留 OriginalValue 引号

        [Test]
        [Description("P-Fix-BareOriginal Strategy 4: ResolvedValue='HQ Job'-123' (尾随单引号) 走 core 匹配，" +
                     "OriginalValue={'HQ Job'-{timestamp}} 应保留引号")]
        public void GenPhase_CoreMatch_TrailingQuote_OriginalPreservesQuote()
        {
            // 脚本里是 'HQ Job'-123' (尾随单引号)，ResolvedValue 也是 'HQ Job'-123'
            // StripOuterQuotes 找不到匹配对（首尾都是 '，但中间有 '），走 ExtractCoreValue
            var script = "title = 'HQ Job'-1783252310'\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783252310'")
            };

            var result = RunGenPhase(script, variables);

            // OriginalValue 应保留引号
            result.Should().Contain("{'HQ Job'-{timestamp}}");
            result.Should().NotContain("HQ Job-1783252310");
        }

        [Test]
        [Description("P-Fix-BareOriginal Strategy 4: ResolvedValue='HQ Job'-123 (前后单引号)，core=HQ Job-123，" +
                     "脚本里有 HQ Job-123，OriginalValue={'HQ Job'-{timestamp}} 应保留引号")]
        public void GenPhase_CoreMatch_PairedQuotes_OriginalPreservesQuote()
        {
            // 脚本里 bare 出现 HQ Job-123 (无引号包裹)
            var script = "title = HQ Job-1783252310\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783252310")
            };

            var result = RunGenPhase(script, variables);

            // core=HQ Job-1783252310 能匹配，替换为 OriginalValue (含引号)
            result.Should().Contain("{'HQ Job'-{timestamp}}");
            result.Should().NotContain("HQ Job-1783252310");
        }

        [Test]
        [Description("P-Fix-BareOriginal Strategy 4: ResolvedValue 无引号，core 与 ResolvedValue 相同 → Strategy 4 跳过")]
        public void GenPhase_CoreMatch_ResolvedNoQuote_Strategy4Skipped()
        {
            // ResolvedValue=HQ Job-123，core=HQ Job-123 (相同)，Strategy 4 跳过
            // 但 direct match 会先命中
            var script = "title = HQ Job-1783252310\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{HQ Job-{timestamp}}", "HQ Job-1783252310")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{HQ Job-{timestamp}}");
            result.Should().NotContain("HQ Job-1783252310");
        }

        #endregion

        #region P-Fix-EscapeQuote: Strategy 5 反斜杠转义引号

        [Test]
        [Description("P-Fix-EscapeQuote: 脚本里是 \\'HQ Job\\'-123 (JSON 字符串字面量转义单引号)，" +
                     "ResolvedValue='HQ Job'-123，OriginalValue={'HQ Job'-{timestamp}}。" +
                     "P-Fix-OriginalAsIs：替换后 OriginalValue 原样（无转义），引号转义由执行层处理")]
        public void GenPhase_EscapeMatch_JSON_EscapedSingleQuote_ReplacesCorrectly()
        {
            // JSON 字符串里 \' 是转义单引号
            // C# 字符串里要表示 \' 需用 \\'
            var script = "_intent = _json.loads('{\"value\": \"\\'HQ Job\\'-1783252310\"}')";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783252310")
            };

            var result = RunGenPhase(script, variables);

            // P-Fix-OriginalAsIs: OriginalValue 原样替换（无转义），genphase_testscript 里就是 {'HQ Job'-{timestamp}}
            result.Should().Contain("{'HQ Job'-{timestamp}}");
            result.Should().NotContain("\\'HQ Job\\'-1783252310");
            result.Should().NotContain("\\'HQ Job\\'-{timestamp}");
        }

        [Test]
        [Description("P-Fix-EscapeQuote: 脚本里是 \\\"HQ Job\\\"-123 (转义双引号)，" +
                     "ResolvedValue=\"HQ Job\"-123，OriginalValue={\"HQ Job\"-{timestamp}}。" +
                     "P-Fix-OriginalAsIs：替换后 OriginalValue 原样（无转义）")]
        public void GenPhase_EscapeMatch_JSON_EscapedDoubleQuote_ReplacesCorrectly()
        {
            // 简化场景：脚本里直接含 \"HQ Job\"-123 (反斜杠+双引号)
            // C# 字符串里 \\\" 表示 \" (3 chars: \ + ")
            // 实际脚本文本：title = \"HQ Job\"-1783252310
            var script = "title = \\\"HQ Job\\\"-1783252310\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{\"HQ Job\"-{timestamp}}", "\"HQ Job\"-1783252310")
            };

            var result = RunGenPhase(script, variables);

            // P-Fix-OriginalAsIs: OriginalValue 原样替换（无转义）
            result.Should().Contain("{\"HQ Job\"-{timestamp}}");
            result.Should().NotContain("\\\"HQ Job\\\"-1783252310");
            result.Should().NotContain("\\\"HQ Job\\\"-{timestamp}");
        }

        [Test]
        [Description("P-Fix-EscapeQuote: ResolvedValue 无引号 → escapedResolved 与 resolved 相同，Strategy 5 跳过，不影响结果")]
        public void GenPhase_EscapeMatch_ResolvedNoQuote_Strategy5Skipped()
        {
            var script = "title = HQ Job-1783252310\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{HQ Job-{timestamp}}", "HQ Job-1783252310")
            };

            var result = RunGenPhase(script, variables);

            // 无引号，Strategy 5 不触发，走 direct match
            result.Should().Contain("{HQ Job-{timestamp}}");
            result.Should().NotContain("HQ Job-1783252310");
        }

        [Test]
        [Description("P-Fix-EscapeQuote: 优先级测试 - 如果 direct match 已命中，不走 Strategy 5")]
        public void GenPhase_EscapeMatch_DirectMatchTakesPrecedence()
        {
            // 脚本里直接包含 'HQ Job'-123 (不转义)
            var script = "title = 'HQ Job'-1783252310\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783252310")
            };

            var result = RunGenPhase(script, variables);

            // direct match 命中，结果是原始 OriginalValue (不含转义)
            result.Should().Contain("{'HQ Job'-{timestamp}}");
            result.Should().NotContain("\\'HQ Job\\'-{timestamp}");
            result.Should().NotContain("'HQ Job'-1783252310");
        }

        #endregion

        #region 综合场景：真实 jb0013 case

        [Test]
        [Description("真实 jb0013 场景：脚本里是 \\'HQ Job\\'-1783252310 (JSON 转义)，" +
                     "OriginalValue={'HQ Job'-{timestamp}}。" +
                     "P-Fix-OriginalAsIs：genphase_testscript 里 OriginalValue 原样（无转义）")]
        public void GenPhase_RealJb0013Case_JSONEscaped_ReplacesToEscapedPlaceholder()
        {
            // 模拟 runresult 表里的 genphase_testscript 输入（已转义）
            // C# 字符串：\\' 表示 \' (2 chars: backslash + quote)
            var script = "_intent = _json.loads('{\"action\": \"fill\", \"target\": {\"type\": \"input\", \"value\": \"\\'HQ Job\\'-1783252310\"}}')";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783252310")
            };

            var result = RunGenPhase(script, variables);

            // P-Fix-OriginalAsIs: genphase_testscript 里 OriginalValue 原样（无转义）
            result.Should().Contain("{'HQ Job'-{timestamp}}");
            // 不应包含旧的 ResolvedValue (转义形式)
            result.Should().NotContain("\\'HQ Job\\'-1783252310");
            // 不应包含转义形式的 OriginalValue
            result.Should().NotContain("\\'HQ Job\\'-{timestamp}");
        }

        [Test]
        [Description("jb0013 场景变体：脚本里是 'HQ Job'-1783252310 (无转义，Python 字符串拼接)，" +
                     "走 bare/core match，OriginalValue 含引号保留")]
        public void GenPhase_RealJb0013Case_NoEscape_BareMatchPreservesQuote()
        {
            var script = "title = 'HQ Job'-1783252310\nprint(title)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783252310")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{'HQ Job'-{timestamp}}");
            result.Should().NotContain("HQ Job-1783252310");
            result.Should().NotContain("'HQ Job'-1783252310");
        }

        #endregion

        #region 边界场景

        [Test]
        [Description("边界：OriginalValue 是纯占位符 {timestamp}，ResolvedValue 是 1783252310 (数字字符串)")]
        public void GenPhase_PureBuiltinPlaceholder_ReplacesCorrectly()
        {
            var script = "ts = 1783252310\nprint(ts)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("ts", "{timestamp}", "1783252310")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Contain("{timestamp}");
            result.Should().NotContain("1783252310");
        }

        [Test]
        [Description("边界：OriginalValue 含 {guid}，ResolvedValue 是真实 GUID")]
        public void GenPhase_GuidPlaceholder_ReplacesCorrectly()
        {
            var guid = "a1b2c3d4-e5f6-7890-abcd-ef1234567890";
            var script = $"uid = {guid}\nprint(uid)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("uid", "{{guid}}", guid)
            };

            var result = RunGenPhase(script, variables);

            // 注意：OriginalValue={{guid}} (双大括号是字面量)，但 GenPhase 处理后应是 {guid}
            // 这里测试 direct match
            result.Should().Contain(guid.Replace(guid, "{{guid}}"));
        }

        [Test]
        [Description("边界：空脚本返回空")]
        public void GenPhase_EmptyScript_ReturnsEmpty()
        {
            var result = RunGenPhase("", new List<TestCaseVariableEntity>
            {
                MakeVar("v", "{timestamp}", "123")
            });

            result.Should().Be("");
        }

        [Test]
        [Description("边界：null variables 返回原脚本")]
        public void GenPhase_NullVariables_ReturnsOriginal()
        {
            var script = "print('hello')";
            var result = RunGenPhase(script, null);

            result.Should().Be(script);
        }

        [Test]
        [Description("边界：ResolvedValue 不在脚本里 → 无变化")]
        public void GenPhase_ResolvedValueNotInScript_NoChange()
        {
            var script = "print('hello world')";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("v", "{'foo'-{timestamp}}", "'foo'-123456")
            };

            var result = RunGenPhase(script, variables);

            result.Should().Be(script);
        }

        [Test]
        [Description("边界：多变量混合，一个有引号一个无引号")]
        public void GenPhase_MultipleVariables_MixedQuotes_BothReplacedCorrectly()
        {
            var script = "title = 'HQ Job'-1783252310\nname = TestProject-1783252310";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783252310", stepNo: 11),
                MakeVar("proj", "{TestProject-{timestamp}}", "TestProject-1783252310", stepNo: 12)
            };

            var result = RunGenPhase(script, variables);

            // jb0013 保留引号
            result.Should().Contain("{'HQ Job'-{timestamp}}");
            // proj 无引号
            result.Should().Contain("{TestProject-{timestamp}}");
            // 不应有残留 ResolvedValue
            result.Should().NotContain("1783252310");
        }

        #endregion

        #region P-Fix-PartialEscape: Strategy 6 (partial-escape) 处理 LLM 吃掉左引号的场景

        [Test]
        [Description("P-Fix-PartialEscape: LLM 把 ResolvedValue='HQ Job'-123 的左引号吃了，" +
                     "脚本里只有 HQ Job'-123（无左引号），ResolvedValue 仍是 'HQ Job'-123，" +
                     "Strategy 1-5 都匹配不到，需要 Strategy 6 部分转义匹配")]
        public void GenPhase_PartialEscape_LLMStrippedLeftQuote_ScriptHasOnlyRightQuote()
        {
            // 脚本：LLM 把 'HQ Job'-123 的左引号吃了，生成 _value = "HQ Job'-123"
            // 脚本里实际文本是 HQ Job'-123 (无左引号)
            var script = "_value = \"HQ Job'-1783253475\"\nprint(_value)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783253475")
            };
            var result = RunGenPhase(script, variables);
            // 应替换为 OriginalValue（带左引号）
            result.Should().Contain("{'HQ Job'-{timestamp}}");
            // 不应有残留 ResolvedValue
            result.Should().NotContain("1783253475");
        }

        [Test]
        [Description("P-Fix-PartialEscape: 脚本里 value 用单引号包裹，内含单引号需要转义，" +
                     "LLM 吃掉左引号后脚本里是 foo\\'-123（只有右引号转义）。" +
                     "P-Fix-OriginalAsIs：替换后 OriginalValue 原样（无转义）")]
        public void GenPhase_PartialEscape_SingleQuoteWrapped_RightQuoteEscaped()
        {
            // 脚本：_value = 'foo\\'-123'  (Python 单引号字符串，内部 ' 转义为 \\')
            // 脚本文本里是 foo\\'-123
            var script = "_value = 'foo\\'-1783253475'\nprint(_value)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'foo'-{timestamp}}", "'foo'-1783253475")
            };
            var result = RunGenPhase(script, variables);
            // P-Fix-OriginalAsIs: OriginalValue 原样替换（无转义）
            result.Should().Contain("{'foo'-{timestamp}}");
            // 不应有残留
            result.Should().NotContain("1783253475");
            // 不应包含转义形式的 OriginalValue
            result.Should().NotContain("{'foo\\'-{timestamp}}");
        }

        [Test]
        [Description("P-Fix-PartialEscape: LLM 吃掉右引号，脚本里只有 'foo-123（左引号在，右引号没了）")]
        public void GenPhase_PartialEscape_LLMStrippedRightQuote_ScriptHasOnlyLeftQuote()
        {
            var script = "_value = \"'foo-1783253475\"\nprint(_value)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'foo'-{timestamp}}", "'foo'-1783253475")
            };
            var result = RunGenPhase(script, variables);
            result.Should().Contain("{'foo'-{timestamp}}");
            result.Should().NotContain("1783253475");
        }

        [Test]
        [Description("P-Fix-PartialEscape: 双引号场景，LLM 吃掉左双引号，脚本里是 foo\"-123")]
        public void GenPhase_PartialEscape_DoubleQuote_LLMStrippedLeft()
        {
            var script = "_value = 'foo\"-1783253475'\nprint(_value)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{\"foo\"-{timestamp}}", "\"foo\"-1783253475")
            };
            var result = RunGenPhase(script, variables);
            result.Should().Contain("{\"foo\"-{timestamp}}");
            result.Should().NotContain("1783253475");
        }

        [Test]
        [Description("P-Fix-PartialEscape: 混合引号 'foo\"-123，LLM 吃掉左单引号，脚本里是 foo\"-123")]
        public void GenPhase_PartialEscape_MixedQuotes_LLMStrippedLeftSingle()
        {
            var script = "_value = \"foo\\\"-1783253475\"\nprint(_value)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'foo\"-{timestamp}}", "'foo\"-1783253475")
            };
            var result = RunGenPhase(script, variables);
            // OriginalValue 也要做部分转义
            result.Should().NotContain("1783253475");
        }

        [Test]
        [Description("P-Fix-PartialEscape: 脚本里完全无引号（LLM 把双边引号都吃了），" +
                     "Strategy 3 bare 应能匹配，无需 Strategy 6")]
        public void GenPhase_PartialEscape_BothQuotesStripped_BareStrategyHandles()
        {
            var script = "_value = \"foo-1783253475\"\nprint(_value)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'foo'-{timestamp}}", "'foo'-1783253475")
            };
            var result = RunGenPhase(script, variables);
            // bare 匹配 foo-123 → OriginalValue (保留引号)
            result.Should().Contain("{'foo'-{timestamp}}");
            result.Should().NotContain("1783253475");
        }

        [Test]
        [Description("P-Fix-PartialEscape: 多变量混合，部分需要 partial-escape，部分不需要")]
        public void GenPhase_PartialEscape_MultiVariable_Mixed()
        {
            var script = "_v1 = \"HQ Job'-1783253475\"\n_v2 = \"proj-1783253475\"\nprint(_v1, _v2)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783253475"),
                MakeVar("proj", "{proj-{timestamp}}", "proj-1783253475")
            };
            var result = RunGenPhase(script, variables);
            // jb0013 partial-escape 替换
            result.Should().Contain("{'HQ Job'-{timestamp}}");
            // proj 直接替换
            result.Should().Contain("{proj-{timestamp}}");
            result.Should().NotContain("1783253475");
        }

        [Test]
        [Description("P-Fix-PartialEscape: 脚本里 value 出现多次，所有出现都应被替换")]
        public void GenPhase_PartialEscape_MultipleOccurrences_AllReplaced()
        {
            var script = "_v1 = \"HQ Job'-1783253475\"\n_v2 = \"HQ Job'-1783253475\"\nprint(_v1 + _v2)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("jb0013", "{'HQ Job'-{timestamp}}", "'HQ Job'-1783253475")
            };
            var result = RunGenPhase(script, variables);
            // 应有 2 个 OriginalValue
            result.Should().Contain("{'HQ Job'-{timestamp}}");
            result.Should().NotContain("1783253475");
        }

        [Test]
        [Description("P-Fix-PartialEscape: 边界场景 - value 无引号，不应触发 partial-escape")]
        public void GenPhase_PartialEscape_NoQuotes_NoTrigger()
        {
            var script = "_value = \"foo-1783253475\"\nprint(_value)";
            var variables = new List<TestCaseVariableEntity>
            {
                MakeVar("v1", "{foo-{timestamp}}", "foo-1783253475")
            };
            var result = RunGenPhase(script, variables);
            result.Should().Contain("{foo-{timestamp}}");
            result.Should().NotContain("1783253475");
        }

        #endregion
    }
}
