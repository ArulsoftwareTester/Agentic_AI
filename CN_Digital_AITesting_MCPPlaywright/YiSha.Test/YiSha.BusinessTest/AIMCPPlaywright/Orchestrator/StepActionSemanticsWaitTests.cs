using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator;

/// <summary>
/// Unit tests for StepActionSemantics wait-detection patterns.
///
/// P-Fix-WaitToLoad: "等待页面加载完成" must bypass VerifyEngine because it is a
/// wait-to-load directive, not a verification assertion. Previously, only steps
/// with explicit duration (e.g., "等待时间10s") bypassed VerifyEngine, causing
/// duration-less wait steps to be misrouted to VerifyEngine which then failed
/// with "Text not found: 等待页面加载完成".
/// </summary>
[TestFixture]
public class StepActionSemanticsWaitTests
{
    [Test]
    public void IsPureWaitWithDuration_ChineseWithSeconds_ShouldReturnTrue()
    {
        StepActionSemantics.IsPureWaitWithDuration("等待时间10s")
            .Should().BeTrue();
    }

    [Test]
    public void IsPureWaitWithDuration_ChineseWithMinutes_ShouldReturnTrue()
    {
        StepActionSemantics.IsPureWaitWithDuration("等待 3 分钟")
            .Should().BeTrue();
    }

    [Test]
    public void IsPureWaitWithDuration_English_ShouldReturnTrue()
    {
        StepActionSemantics.IsPureWaitWithDuration("wait 5 seconds")
            .Should().BeTrue();
    }

    [Test]
    public void IsPureWaitWithDuration_PageLoadDirectiveWithoutDuration_ShouldReturnFalse()
    {
        // "等待页面加载完成" has no duration → IsPureWaitWithDuration must return false.
        // This is handled by IsWaitToLoadDirective instead.
        StepActionSemantics.IsPureWaitWithDuration("等待页面加载完成")
            .Should().BeFalse();
    }

    [Test]
    public void IsWaitToLoadDirective_ChinesePageLoadComplete_ShouldReturnTrue()
    {
        StepActionSemantics.IsWaitToLoadDirective("等待页面加载完成")
            .Should().BeTrue();
    }

    [Test]
    public void IsWaitToLoadDirective_ChineseLoadComplete_ShouldReturnTrue()
    {
        StepActionSemantics.IsWaitToLoadDirective("等待加载完成")
            .Should().BeTrue();
    }

    [Test]
    public void IsWaitToLoadDirective_EnglishWaitForPageLoad_ShouldReturnTrue()
    {
        StepActionSemantics.IsWaitToLoadDirective("wait for page load")
            .Should().BeTrue();
    }

    [Test]
    public void IsWaitToLoadDirective_VerifyAction_ShouldReturnFalse()
    {
        // Verification assertions must NOT match wait-to-load patterns.
        StepActionSemantics.IsWaitToLoadDirective("验证表格首行Import Status列显示Completed")
            .Should().BeFalse();
    }

    [Test]
    public void IsWaitToLoadDirective_TableCellWait_ShouldReturnFalse()
    {
        // P-Fix-WaitToLoadRegex: "等待表格首行...显示'Completed'" must NOT match
        // IsWaitToLoadDirective. The old regex `^等待.*(?:complete|完成)` matched
        // "Completed" in the text, wrongly bypassing VerifyEngine. The fix requires
        // "加载" (loading) keyword — so table-cell wait steps reach VerifyEngine and
        // route to wait_until assertion.
        StepActionSemantics.IsWaitToLoadDirective("等待表格首行'Import Status'列显示'Completed'")
            .Should().BeFalse();
    }

    [Test]
    public void IsWaitAction_TableCellWait_ShouldReturnTrue()
    {
        // IsWaitAction is broader than IsWaitToLoadDirective — matches any action
        // starting with 等待/wait. Used by VerifyIntentBuilder to route to wait_until.
        StepActionSemantics.IsWaitAction("等待表格首行'Import Status'列显示'Completed'")
            .Should().BeTrue();
    }

    [Test]
    public void IsWaitAction_VerifyAction_ShouldReturnFalse()
    {
        StepActionSemantics.IsWaitAction("验证表格首行'Import Status'列显示'In Progress'")
            .Should().BeFalse();
    }

    [Test]
    public void IsWaitAction_PageLoadDirective_ShouldReturnTrue()
    {
        // IsWaitAction returns true for ALL 等待/wait actions, including page-load
        // directives. The distinction is handled by ShouldBypassVerifyEngine which
        // checks IsWaitToLoadDirective separately.
        StepActionSemantics.IsWaitAction("等待页面加载完成")
            .Should().BeTrue();
    }

    [Test]
    public void IsWaitAction_EnglishWait_ShouldReturnTrue()
    {
        StepActionSemantics.IsWaitAction("wait for element to be visible")
            .Should().BeTrue();
    }

    [Test]
    public void ShouldBypassVerifyEngine_TableCellWait_ShouldReturnFalse()
    {
        // P-Fix-WaitToLoadRegex: "等待表格首行...显示'Completed'" must NOT bypass
        // VerifyEngine — it should enter VerifyEngine and route to wait_until.
        var step = new TestStep { Action = "等待表格首行'Import Status'列显示'Completed'" };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeFalse();
    }

    [Test]
    public void ShouldBypassVerifyEngine_WaitForPageLoadComplete_ShouldReturnTrue()
    {
        // P-Fix-WaitToLoad: "等待页面加载完成" must bypass VerifyEngine to avoid
        // the spurious "Text not found: 等待页面加载完成" failure.
        var step = new TestStep { Action = "等待页面加载完成" };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeTrue();
    }

    [Test]
    public void ShouldBypassVerifyEngine_WaitWithDuration_ShouldReturnTrue()
    {
        var step = new TestStep { Action = "等待时间10s" };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeTrue();
    }

    [Test]
    public void ShouldBypassVerifyEngine_TableVerifyAction_ShouldReturnFalse()
    {
        // Verification assertions must NOT bypass VerifyEngine.
        var step = new TestStep { Action = "验证表格首行Import Status列显示Completed" };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeFalse();
    }
}

/// <summary>
/// P-Fix-WaitNoTarget: wait steps with no concrete element target (e.g. "wait page")
/// must bypass VerifyEngine. IsReadOnlyStep("wait page") matches ^wait\b, so the step
/// entered VerifyIntentBuilder which emitted a verify intent with target.type=body, no
/// label and context inferred as "page" → VerifyEngine asserted visibility of a
/// non-existent body target → spurious "Element '' should be visible but is not
/// visible" (VISIBILITY_MISMATCH).
/// Evidence: case 1022268442033655808 (Move TM/TB/SG) step1 "wait page" — the
/// case-level TSC skeleton carries no intent_hint, and the engine received
/// {"action":"verify","expectation":"wait page","target":{"type":"body",...}}.
/// </summary>
[TestFixture]
public class StepActionSemanticsWaitNoTargetTests
{
    [Test]
    public void ShouldBypassVerifyEngine_WaitPage_NoHint_ShouldReturnTrue()
    {
        var step = new TestStep { Action = "wait page" };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeTrue();
    }

    [Test]
    public void ShouldBypassVerifyEngine_WaitPage_PageContextHint_ShouldReturnTrue()
    {
        // context=page alone carries no locatable element — the verify intent would
        // still be a body-visibility assertion.
        var step = new TestStep
        {
            Action = "wait page",
            IntentHint = "{\"action\":\"wait\",\"context\":\"page\",\"target_type\":\"page\",\"label\":\"页面\"}",
        };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeTrue();
    }

    [Test]
    public void ShouldBypassVerifyEngine_WaitPage_LabelHint_ShouldReturnFalse()
    {
        // Element wait with a real label keeps legacy VerifyEngine routing
        // (VerifyIntentBuilder emits a proper text/element wait).
        var step = new TestStep
        {
            Action = "wait page",
            IntentHint = "{\"action\":\"wait\",\"label\":\"Dashboard\"}",
        };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeFalse();
    }

    [Test]
    public void ShouldBypassVerifyEngine_WaitPage_TableContextHint_ShouldReturnFalse()
    {
        // Table-cell waits still enter VerifyEngine for the wait_until assertion.
        var step = new TestStep
        {
            Action = "wait page",
            IntentHint = "{\"action\":\"wait\",\"context\":\"table\",\"column\":\"Import Status\"}",
        };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeFalse();
    }

    [Test]
    public void ShouldBypassVerifyEngine_ChineseWaitPage_NoLoadKeyword_ShouldReturnTrue()
    {
        // "等待页面" (standardized Chinese variant without 加载) — no element target.
        var step = new TestStep { Action = "等待页面" };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeTrue();
    }

    [Test]
    public void ShouldBypassVerifyEngine_WaitForPageLoad_StillBypasses()
    {
        // The existing IsWaitToLoadDirective path must remain intact.
        var step = new TestStep { Action = "wait for page load" };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeTrue();
    }

    [Test]
    public void ShouldBypassVerifyEngine_TableCellWait_StillEntersVerifyEngine()
    {
        // The wait_until path (IsWaitAction + context=table) must remain intact.
        var step = new TestStep { Action = "等待表格首行'Import Status'列显示'Completed'" };
        StepActionSemantics.ShouldBypassVerifyEngine(step)
            .Should().BeFalse();
    }
}
