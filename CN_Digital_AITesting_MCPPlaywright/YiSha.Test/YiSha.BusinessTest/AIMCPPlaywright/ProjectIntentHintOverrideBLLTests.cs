using System.Collections.Generic;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P0 ProjectIntentHintOverrideBLL 单元测试。
    ///
    /// 覆盖点：
    ///   - GlobMatch 通配符匹配（*、空 pattern、特殊字符转义）
    ///   - ApplyOverridesAsync 命中规则覆写 context/target_type
    ///   - ApplyOverridesAsync 未命中规则保持原 IntentHint
    ///   - ApplyOverridesAsync 空入参防御
    ///   - Priority 优先级（高优先级命中后不再匹配低优先级）
    ///   - 异常容错（service 抛异常不破坏主流程）
    /// </summary>
    [TestFixture]
    public class ProjectIntentHintOverrideBLLTests
    {
        private Mock<ProjectIntentHintOverrideService> _serviceMock;
        private ProjectIntentHintOverrideBLL _bll;

        [SetUp]
        public void Setup()
        {
            _serviceMock = new Mock<ProjectIntentHintOverrideService>();
            _bll = new ProjectIntentHintOverrideBLL(_serviceMock.Object);
        }

        #region GlobMatch — 通配符匹配

        [Test]
        public void GlobMatch_PureWildcard_ShouldMatchAnything()
        {
            /* * 单字符通配一切 */
            ProjectIntentHintOverrideBLL.GlobMatch("*", "anything").Should().BeTrue();
            ProjectIntentHintOverrideBLL.GlobMatch("*", "").Should().BeTrue();
        }

        [Test]
        public void GlobMatch_EmptyPattern_ShouldReturnFalse()
        {
            ProjectIntentHintOverrideBLL.GlobMatch("", "abc").Should().BeFalse();
            ProjectIntentHintOverrideBLL.GlobMatch(null, "abc").Should().BeFalse();
        }

        [Test]
        public void GlobMatch_ContainsPattern_ShouldMatchSubstring()
        {
            /* *create new*button* 匹配 "click 'create new' button" */
            ProjectIntentHintOverrideBLL
                .GlobMatch("*create new*button*", "click 'create new' button")
                .Should().BeTrue();
        }

        [Test]
        public void GlobMatch_ExactPattern_ShouldMatchExact()
        {
            /* 无 * 的模式要求完全相等 */
            ProjectIntentHintOverrideBLL
                .GlobMatch("click submit", "click submit")
                .Should().BeTrue();
        }

        [Test]
        public void GlobMatch_ExactPattern_NotMatchDifferent()
        {
            ProjectIntentHintOverrideBLL
                .GlobMatch("click submit", "click submit button")
                .Should().BeFalse();
        }

        [Test]
        public void GlobMatch_SpecialRegexChars_ShouldBeEscaped()
        {
            /* 模式中的 . + ? 等正则元字符应被转义为字面量 */
            ProjectIntentHintOverrideBLL
                .GlobMatch("click btn.save", "click btn.save")
                .Should().BeTrue();
            ProjectIntentHintOverrideBLL
                .GlobMatch("click btn.save", "click btnXsave")
                .Should().BeFalse("点号应作为字面量，不允当任意字符");
        }

        [Test]
        public void GlobMatch_CaseSensitive_AfterLowerInvariant()
        {
            /* BLL 调用方在匹配前已 ToLowerInvariant 双方，GlobMatch 本身按字面大小写 */
            ProjectIntentHintOverrideBLL
                .GlobMatch("*create*", "click create new")
                .Should().BeTrue();
        }

        #endregion

        #region ApplyOverridesAsync — 覆写逻辑

        [Test]
        public async Task ApplyOverridesAsync_NullSteps_ShouldNoOp()
        {
            /* 防御：steps=null 不应抛异常 */
            await _bll.ApplyOverridesAsync(null, projectId: 1);
            _serviceMock.Verify(s => s.GetEnabledByProjectAsync(It.IsAny<long>()), Times.Never,
                "steps=null 时不应查 service");
        }

        [Test]
        public async Task ApplyOverridesAsync_EmptySteps_ShouldNoOp()
        {
            await _bll.ApplyOverridesAsync(new List<TestStep>(), projectId: 1);
            _serviceMock.Verify(s => s.GetEnabledByProjectAsync(It.IsAny<long>()), Times.Never);
        }

        [Test]
        public async Task ApplyOverridesAsync_InvalidProjectId_ShouldNoOp()
        {
            /* projectId <= 0 应跳过 */
            var steps = new List<TestStep> { new TestStep { Action = "click", IntentHint = "{}" } };
            await _bll.ApplyOverridesAsync(steps, projectId: 0);
            _serviceMock.Verify(s => s.GetEnabledByProjectAsync(It.IsAny<long>()), Times.Never);
        }

        [Test]
        public async Task ApplyOverridesAsync_NoRulesFromService_ShouldKeepOriginalIntentHint()
        {
            /* service 返回空列表 → 不覆写 */
            _serviceMock
                .Setup(s => s.GetEnabledByProjectAsync(It.IsAny<long>()))
                .ReturnsAsync(new List<ProjectIntentHintOverrideEntity>());

            var step = new TestStep
            {
                Action = "Click 'CREATE NEW' button",
                IntentHint = "{\"context\":\"modal\",\"action\":\"click\",\"target_type\":\"button\"}"
            };
            await _bll.ApplyOverridesAsync(new List<TestStep> { step }, projectId: 1);

            step.IntentHint.Should().Contain("\"context\":\"modal\"",
                "无规则时应保持原 IntentHint 不变");
        }

        [Test]
        public async Task ApplyOverridesAsync_MatchingRule_ShouldOverrideContextAndTargetType()
        {
            /* 命中规则：覆写 context=page, target_type=button */
            var rules = new List<ProjectIntentHintOverrideEntity>
            {
                new ProjectIntentHintOverrideEntity
                {
                    Id = 100,
                    ProjectId = 1,
                    Pattern = "*create new*button*",
                    OverrideContext = "page",
                    OverrideTargetType = "button",
                    Priority = 10,
                    Enabled = true
                }
            };
            _serviceMock
                .Setup(s => s.GetEnabledByProjectAsync(1))
                .ReturnsAsync(rules);

            var step = new TestStep
            {
                Action = "Click 'CREATE NEW' button",
                IntentHint = "{\"context\":\"modal\",\"action\":\"click\",\"target_type\":\"button\"}"
            };
            await _bll.ApplyOverridesAsync(new List<TestStep> { step }, projectId: 1);

            step.IntentHint.Should().Contain("\"context\":\"page\"",
                "命中规则后 context 应被覆写为 page");
            step.IntentHint.Should().Contain("\"target_type\":\"button\"");
            /* action 不应被覆写 */
            step.IntentHint.Should().Contain("\"action\":\"click\"");
        }

        [Test]
        public async Task ApplyOverridesAsync_NoMatch_ShouldKeepOriginalIntentHint()
        {
            /* 步骤描述不匹配 pattern → 保持原 IntentHint */
            var rules = new List<ProjectIntentHintOverrideEntity>
            {
                new ProjectIntentHintOverrideEntity
                {
                    ProjectId = 1,
                    Pattern = "*delete*button*",
                    OverrideContext = "page",
                    Priority = 10,
                    Enabled = true
                }
            };
            _serviceMock
                .Setup(s => s.GetEnabledByProjectAsync(1))
                .ReturnsAsync(rules);

            var step = new TestStep
            {
                Action = "Click 'CREATE NEW' button",
                IntentHint = "{\"context\":\"modal\",\"action\":\"click\"}"
            };
            await _bll.ApplyOverridesAsync(new List<TestStep> { step }, projectId: 1);

            step.IntentHint.Should().Contain("\"context\":\"modal\"",
                "未命中 pattern 应保持原 context");
        }

        [Test]
        public async Task ApplyOverridesAsync_HigherPriorityWins_ShouldOnlyApplyFirstMatch()
        {
            /* 两条规则都能匹配，高优先级先匹配命中后不再继续 */
            var rules = new List<ProjectIntentHintOverrideEntity>
            {
                new ProjectIntentHintOverrideEntity
                {
                    Id = 1,
                    ProjectId = 1,
                    Pattern = "*create*",
                    OverrideContext = "page",      /* 高优先级 */
                    Priority = 100,
                    Enabled = true
                },
                new ProjectIntentHintOverrideEntity
                {
                    Id = 2,
                    ProjectId = 1,
                    Pattern = "*create*",
                    OverrideContext = "form",      /* 低优先级，不应被应用 */
                    Priority = 10,
                    Enabled = true
                }
            };
            _serviceMock
                .Setup(s => s.GetEnabledByProjectAsync(1))
                .ReturnsAsync(rules);

            var step = new TestStep
            {
                Action = "click create new",
                IntentHint = "{\"context\":\"modal\",\"action\":\"click\"}"
            };
            await _bll.ApplyOverridesAsync(new List<TestStep> { step }, projectId: 1);

            step.IntentHint.Should().Contain("\"context\":\"page\"",
                "高优先级规则应胜出");
            step.IntentHint.Should().NotContain("\"context\":\"form\"",
                "低优先级规则不应被应用");
        }

        [Test]
        public async Task ApplyOverridesAsync_StepWithEmptyIntentHint_ShouldBeFilledFromRule()
        {
            /* P1-NVR: 空 IntentHint 时，BLL 会填 `{}` 再应用规则，
               让 NVR (wait_navigation) 等配置即使 LLM 未输出 IntentHint 也能注入。 */
            var rules = new List<ProjectIntentHintOverrideEntity>
            {
                new ProjectIntentHintOverrideEntity
                {
                    ProjectId = 1, Pattern = "*", OverrideContext = "page", Priority = 1, Enabled = true
                }
            };
            _serviceMock
                .Setup(s => s.GetEnabledByProjectAsync(1))
                .ReturnsAsync(rules);

            var step = new TestStep { Action = "click", IntentHint = "" };
            await _bll.ApplyOverridesAsync(new List<TestStep> { step }, projectId: 1);

            step.IntentHint.Should().NotBeEmpty("空 IntentHint 应被规则填充");
            step.IntentHint.Should().Contain("\"context\":\"page\"", "应从规则继承 OverrideContext");
        }

        [Test]
        public async Task ApplyOverridesAsync_StepWithEmptyAction_ShouldBeSkipped()
        {
            /* Action 为空应跳过（防御） */
            _serviceMock
                .Setup(s => s.GetEnabledByProjectAsync(1))
                .ReturnsAsync(new List<ProjectIntentHintOverrideEntity>
                {
                    new ProjectIntentHintOverrideEntity { Pattern = "*", OverrideContext = "page", Priority = 1, Enabled = true }
                });

            var step = new TestStep { Action = "", IntentHint = "{\"context\":\"modal\"}" };
            await _bll.ApplyOverridesAsync(new List<TestStep> { step }, projectId: 1);

            step.IntentHint.Should().Be("{\"context\":\"modal\"}",
                "Action 为空应跳过不处理");
        }

        [Test]
        public async Task ApplyOverridesAsync_ServiceThrows_ShouldNotPropagateException()
        {
            /* service 抛异常 → BLL 不应把异常传播到主流程 */
            _serviceMock
                .Setup(s => s.GetEnabledByProjectAsync(It.IsAny<long>()))
                .ThrowsAsync(new System.Exception("db connection lost"));

            var step = new TestStep
            {
                Action = "click",
                IntentHint = "{\"context\":\"modal\"}"
            };
            /* 不应抛 */
            await _bll.Invoking(b => b.ApplyOverridesAsync(new List<TestStep> { step }, projectId: 1))
                .Should().NotThrowAsync();
            /* 原 IntentHint 保持不变 */
            step.IntentHint.Should().Be("{\"context\":\"modal\"}");
        }

        [Test]
        public async Task ApplyOverridesAsync_MultipleSteps_OnlyMatchingOnesOverridden()
        {
            /* 多步骤场景：只有命中 pattern 的步骤被覆写 */
            var rules = new List<ProjectIntentHintOverrideEntity>
            {
                new ProjectIntentHintOverrideEntity
                {
                    ProjectId = 1,
                    Pattern = "*create new*",
                    OverrideContext = "page",
                    Priority = 10,
                    Enabled = true
                }
            };
            _serviceMock
                .Setup(s => s.GetEnabledByProjectAsync(1))
                .ReturnsAsync(rules);

            var step1 = new TestStep
            {
                Action = "Click 'CREATE NEW' button",
                IntentHint = "{\"context\":\"modal\",\"action\":\"click\"}"
            };
            var step2 = new TestStep
            {
                Action = "Fill the form",
                IntentHint = "{\"context\":\"form\",\"action\":\"fill\"}"
            };
            await _bll.ApplyOverridesAsync(new List<TestStep> { step1, step2 }, projectId: 1);

            step1.IntentHint.Should().Contain("\"context\":\"page\"",
                "step1 命中 pattern 应被覆写");
            step2.IntentHint.Should().Contain("\"context\":\"form\"",
                "step2 未命中 pattern 应保持原值");
        }

        [Test]
        public async Task ApplyOverridesAsync_RuleWithEmptyOverrideContext_ShouldNotOverrideContext()
        {
            /* 规则只指定 OverrideTargetType，不指定 OverrideContext → 只覆写 target_type */
            var rules = new List<ProjectIntentHintOverrideEntity>
            {
                new ProjectIntentHintOverrideEntity
                {
                    ProjectId = 1,
                    Pattern = "*create*",
                    OverrideContext = "",          /* 空，不覆写 */
                    OverrideTargetType = "link",   /* 有值，覆写 */
                    Priority = 10,
                    Enabled = true
                }
            };
            _serviceMock
                .Setup(s => s.GetEnabledByProjectAsync(1))
                .ReturnsAsync(rules);

            var step = new TestStep
            {
                Action = "click create new",
                IntentHint = "{\"context\":\"modal\",\"target_type\":\"button\"}"
            };
            await _bll.ApplyOverridesAsync(new List<TestStep> { step }, projectId: 1);

            step.IntentHint.Should().Contain("\"context\":\"modal\"",
                "OverrideContext 为空不应覆写");
            step.IntentHint.Should().Contain("\"target_type\":\"link\"",
                "OverrideTargetType 有值应覆写");
        }

        #endregion
    }
}
