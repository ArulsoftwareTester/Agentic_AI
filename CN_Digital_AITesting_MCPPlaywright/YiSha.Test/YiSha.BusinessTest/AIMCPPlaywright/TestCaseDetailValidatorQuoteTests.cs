using System;
using System.Reflection;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Spec: case-generation-pipeline-end-to-end-audit Rule 5 — conditional-branch
    /// structural validator. P-Fix-ValidatorQuoteFalsePositive (2026-08-31) regression guard.
    ///
    /// Bug: the validator matched conditional-branch keywords ('当...时', '重试', ...)
    /// against the WHOLE TestCaseDetail, including QUOTED expected-result text.
    /// Evidence: batch run rejected when a step was
    ///   "4.Verify error message '当 allmcptool=0 时，testcaseid 不能为空' appears"
    /// The 当...时 belongs to the expected UI error message (quoted data), not to the
    /// step instruction, so the whole 10-case batch was wrongly rejected.
    ///
    /// Fix: strip quoted spans ('...', "...", “...”, ‘...’) BEFORE keyword matching.
    /// ValidateTestCaseDetail was made `internal static` (pure function) so these tests
    /// can invoke it via reflection without constructing the DI-heavy controller.
    /// </summary>
    [TestFixture]
    public class TestCaseDetailValidatorQuoteTests
    {
        private static MethodInfo ValidatorMethod =>
            typeof(YiSha.Admin.WebApi.Controllers.TestCaseController)
                .GetMethod("ValidateTestCaseDetail",
                    BindingFlags.NonPublic | BindingFlags.Public | BindingFlags.Static)
                ?? throw new InvalidOperationException(
                    "ValidateTestCaseDetail must be a static method on TestCaseController " +
                    "(P-Fix-ValidatorQuoteFalsePositive made it internal static for testability)");

        private static string Validate(string detail)
        {
            return (string)ValidatorMethod.Invoke(null, new object[] { detail });
        }

        // ============================================================
        // Real-world regression: the exact step that blocked the batch
        // ============================================================

        [Test]
        public void Quoted_Expected_Error_Message_With_Dang_Shi_Should_Pass()
        {
            var detail = "1.Select 'Testing Coworker' in project navigator\r\n" +
                         "2.Click header menu 'Test Case Library'\r\n" +
                         "3.Fill 'id' with boundary value: empty string\r\n" +
                         "4.Verify error message '当 allmcptool=0 时，testcaseid 不能为空' appears";

            Validate(detail).Should().BeNull(
                "'当...时' inside single quotes is expected-result DATA, not a conditional instruction");
        }

        // ============================================================
        // Quoted text must not trigger ANY conditional keyword
        // ============================================================

        [Test]
        public void Quoted_Text_Containing_Retry_Keyword_Should_Pass()
        {
            Validate("1.Click 'Submit'\r\n2.Verify message '重试失败' appears").Should().BeNull(
                "'重试' inside quotes is quoted message text, not a retry instruction");
        }

        [Test]
        public void Quoted_Text_Containing_IfThen_Should_Pass()
        {
            Validate("1.Click 'Save'\r\n2.Verify toast 'if save fails then retry manually' is NOT shown").Should().BeNull(
                "'if...then' inside single quotes is quoted text");
        }

        [Test]
        public void Double_Quoted_And_Chinese_Quoted_Text_Should_Be_Stripped()
        {
            Validate("1.Click \"提交\"\r\n2.Verify \"如果失败就重试\" not shown").Should().BeNull(
                "double-quoted span containing 如果...就 must be stripped");

            Validate("1.Click “提交”\r\n2.Verify ‘当失败时提示’ not shown").Should().BeNull(
                "Chinese quote spans containing 当...时 must be stripped");
        }

        // ============================================================
        // Genuine conditional-branch instructions (outside quotes) still rejected
        // ============================================================

        [Test]
        public void Unquoted_Dang_Shi_Instruction_Should_Be_Rejected()
        {
            var result = Validate("1.Fill 'name' with abc\r\n2.当 出现弹窗 时 点击确定按钮");
            result.Should().NotBeNullOrEmpty("a real conditional instruction outside quotes must be rejected");
            result.Should().Contain("当...时");
        }

        [Test]
        public void Unquoted_Retry_Instruction_Should_Be_Rejected()
        {
            var result = Validate("1.Click 'Save'\r\n2.重试点击保存按钮");
            result.Should().NotBeNullOrEmpty("'重试' as a step instruction must be rejected");
        }

        [Test]
        public void Unquoted_IfThen_Instruction_Should_Be_Rejected()
        {
            var result = Validate("1.Open form 'Account'\r\n2.if validation fails then click Cancel");
            result.Should().NotBeNullOrEmpty("'if...then' as a step instruction must be rejected");
        }

        // ============================================================
        // Boundary cases
        // ============================================================

        [Test]
        public void Null_Or_Empty_Detail_Should_Pass()
        {
            Validate(null).Should().BeNull();
            Validate(string.Empty).Should().BeNull();
        }

        [Test]
        public void Clean_Atomic_Steps_Should_Pass()
        {
            var detail = "1.Login as admin\r\n" +
                         "2.Click menu 'Test Case Library'\r\n" +
                         "3.Click column header 'Test Case ID'\r\n" +
                         "4.Verify rows are sorted ascending by Test Case ID";

            Validate(detail).Should().BeNull();
        }

        [Test]
        public void Unbalanced_Single_Quote_Should_Not_Crash_Or_Hide_Real_Instruction()
        {
            // An unterminated quote span is NOT stripped (regex needs the closing quote),
            // so a real conditional instruction after an apostrophe is still caught.
            var result = Validate("1.Click 'Save\r\n2.当 弹窗出现 时 点击关闭");
            result.Should().NotBeNullOrEmpty(
                "unbalanced quote must not strip the rest of the line and hide a real conditional instruction");
        }
    }
}
