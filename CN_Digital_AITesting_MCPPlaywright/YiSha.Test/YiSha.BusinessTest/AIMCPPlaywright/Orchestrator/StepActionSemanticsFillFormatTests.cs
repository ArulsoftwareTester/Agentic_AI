using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator;

/// <summary>
/// Unit tests for StepActionSemantics.InferIntentHintFromAction fill format parsing.
///
/// Bug fix (2026-07-29, Phase 6 / B1): Previous code unconditionally used
/// Label=quotes[0], Value=quotes[1] for ALL fill formats. This only suited
/// the Chinese format ("在'LABEL'文本框输入'VALUE'") but REVERSED the
/// English format produced by case_generator_v2._build_fill_step
/// ("Fill 'VALUE' into ... label 'LABEL'"). The reversed inference caused
/// MCP to search for label=VALUE (e.g. "{AutoTest-Modal-1785324741}")
/// → "Input not found" → step failed.
///
/// Evidence: runGuid=ad40d443 Step5
///   Action: Fill '{AutoTest-Modal-1785324741}' into the input field with
///           label or placeholder 'Test Case ID'
///   Old inference: label={AutoTest-Modal-1785324741}/value=Test Case ID (WRONG)
///   New inference: value={AutoTest-Modal-1785324741}/label=Test Case ID (CORRECT)
///
/// Fix: Detect English format via sentinel ("into" AND ("label or placeholder"
/// OR "label")) → quotes[0]=VALUE, quotes[1]=LABEL. Chinese format preserves
/// original behavior (quotes[0]=LABEL, quotes[1]=VALUE).
/// </summary>
[TestFixture]
public class StepActionSemanticsFillFormatTests
{
    /// <summary>
    /// English format from case_generator_v2._build_fill_step:
    ///   "Fill 'VALUE' into the input field with label or placeholder 'LABEL'"
    /// Expect: Value=quotes[0], Label=quotes[1]
    /// </summary>
    [Test]
    public void InferIntentHintFromAction_EnglishFillFormat_LabelOrPlaceholder_ValueFirstThenLabel()
    {
        var action = "Fill '{AutoTest-Modal-1785324741}' into the input field with label or placeholder 'Test Case ID'";
        var hint = StepActionSemantics.InferIntentHintFromAction(action);

        hint.Should().NotBeNull();
        hint.Action.Should().Be("fill");
        hint.Context.Should().Be("form");
        hint.TargetType.Should().Be("input");
        hint.Value.Should().Be("{AutoTest-Modal-1785324741}");
        hint.Label.Should().Be("Test Case ID");
    }

    /// <summary>
    /// English format variant: "Fill 'VALUE' into ... label 'LABEL'"
    /// (without "or placeholder" suffix). Sentinel is just "label".
    /// Expect: Value=quotes[0], Label=quotes[1]
    /// </summary>
    [Test]
    public void InferIntentHintFromAction_EnglishFillFormat_LabelOnly_ValueFirstThenLabel()
    {
        var action = "Fill 'admin@example.com' into the input field label 'Email'";
        var hint = StepActionSemantics.InferIntentHintFromAction(action);

        hint.Should().NotBeNull();
        hint.Action.Should().Be("fill");
        hint.Value.Should().Be("admin@example.com");
        hint.Label.Should().Be("Email");
    }

    /// <summary>
    /// Chinese format: "在'LABEL'文本框输入'VALUE'"
    /// Expect: Label=quotes[0], Value=quotes[1] (OPPOSITE of English)
    /// </summary>
    [Test]
    public void InferIntentHintFromAction_ChineseFillFormat_LabelFirstThenValue()
    {
        var action = "在'用户名'文本框输入'admin'";
        var hint = StepActionSemantics.InferIntentHintFromAction(action);

        hint.Should().NotBeNull();
        hint.Action.Should().Be("fill");
        hint.Context.Should().Be("form");
        hint.TargetType.Should().Be("input");
        hint.Label.Should().Be("用户名");
        hint.Value.Should().Be("admin");
    }

    /// <summary>
    /// Chinese format variant: "在'LABEL'中输入'VALUE'"
    /// Expect: Label=quotes[0], Value=quotes[1]
    /// </summary>
    [Test]
    public void InferIntentHintFromAction_ChineseFillFormat_中_Input_LabelFirstThenValue()
    {
        var action = "在'密码'中输入'secret123'";
        var hint = StepActionSemantics.InferIntentHintFromAction(action);

        hint.Should().NotBeNull();
        hint.Action.Should().Be("fill");
        hint.Label.Should().Be("密码");
        hint.Value.Should().Be("secret123");
    }

    /// <summary>
    /// Single-quote format: "Fill 'VALUE' into the input field"
    /// (no "label" keyword — only one quoted string).
    /// Expect: Value=quotes[0], Label unset (empty/null)
    /// </summary>
    [Test]
    public void InferIntentHintFromAction_SingleQuoteFillFormat_ValueOnly_NoLabel()
    {
        var action = "Fill 'some value' into the input field";
        var hint = StepActionSemantics.InferIntentHintFromAction(action);

        hint.Should().NotBeNull();
        hint.Action.Should().Be("fill");
        hint.Value.Should().Be("some value");
        hint.Label.Should().BeNullOrEmpty();
    }

    /// <summary>
    /// Non-fill action (click) must NOT be parsed as fill.
    /// Expect: hint.Action != "fill" (or hint == null for unmatched)
    /// </summary>
    [Test]
    public void InferIntentHintFromAction_ClickAction_NotTreatedAsFill()
    {
        var action = "Click 'Submit' button";
        var hint = StepActionSemantics.InferIntentHintFromAction(action);

        hint.Should().NotBeNull();
        hint.Action.Should().Be("click");
        hint.Action.Should().NotBe("fill");
    }

    /// <summary>
    /// Empty / whitespace action returns null (cannot infer).
    /// </summary>
    [Test]
    public void InferIntentHintFromAction_EmptyAction_ReturnsNull()
    {
        StepActionSemantics.InferIntentHintFromAction("")
            .Should().BeNull();
        StepActionSemantics.InferIntentHintFromAction("   ")
            .Should().BeNull();
    }
}
