using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 知识库 IoC 动态加载测试
    ///
    /// 测试覆盖:
    ///   - OneFormaKnowledgeProvider: 硬编码知识库（原 OrchestratorKnowledgeBase）
    ///   - DatabaseKnowledgeProvider: 数据库知识库（从 TermKnowledgeEntity 表加载）
    ///   - KnowledgeProviderFactory: 按 projectName 自动路由
    /// </summary>
    [TestFixture]
    public class OrchestratorKnowledgeBaseTests
    {
        #region OneFormaKnowledgeProvider 测试 (原 OrchestratorKnowledgeBase)

        [Test]
        public async Task OneFormaKnowledge_Context_ShouldNotBeEmpty_ReplacesDifyKnowledgeRetrieval()
        {
            var provider = new OneFormaKnowledgeProvider();
            var context = await provider.GetKnowledgeAsync(0);
            context.Should().NotBeNullOrEmpty();
        }

        [Test]
        public async Task OneFormaKnowledge_Context_ShouldContainLoginPage_DifyRequiredPage()
        {
            var provider = new OneFormaKnowledgeProvider();
            var context = await provider.GetKnowledgeAsync(0);
            context.Should().Contain("Login Page");
            context.Should().Contain("https://ch-prestg-web.oneforma2.com/center/login");
        }

        [Test]
        public async Task OneFormaKnowledge_Context_ShouldContainHomePage_DifyRequiredPage()
        {
            var provider = new OneFormaKnowledgeProvider();
            var context = await provider.GetKnowledgeAsync(0);
            context.Should().Contain("Home Page");
            context.Should().Contain("https://ch-prestg-web.oneforma2.com/webapp/pm/dashboardPage");
        }

        [Test]
        public async Task OneFormaKnowledge_Context_ShouldContainAllCorePages_MatchesOnFormaKnowledge()
        {
            var provider = new OneFormaKnowledgeProvider();
            var context = await provider.GetKnowledgeAsync(0);
            context.Should().Contain("Dashboard Page");
            context.Should().Contain("Jobs Page");
            context.Should().Contain("Projects Page");
            context.Should().Contain("Applicants Page");
            context.Should().Contain("Certification Management Page");
            context.Should().Contain("Manual Grading Page");
            context.Should().Contain("Question Bank Page");
            context.Should().Contain("Surveys Page");
            context.Should().Contain("Resources Management Page");
            context.Should().Contain("Service Management Page");
            context.Should().Contain("Payments Page");
            context.Should().Contain("Groups and Roles Page");
            context.Should().Contain("Users Page");
            context.Should().Contain("Template Management Page");
            context.Should().Contain("Whitelist Management Page");
            context.Should().Contain("TASKS Page");
        }

        [Test]
        public async Task OneFormaKnowledge_EachPageSection_ShouldHaveUrlAndStepsToAccess()
        {
            var provider = new OneFormaKnowledgeProvider();
            var context = await provider.GetKnowledgeAsync(0);
            var sections = context.Split("***");
            sections.Length.Should().BeGreaterThan(16);
            foreach (var section in sections)
            {
                if (string.IsNullOrWhiteSpace(section)) continue;
                section.Should().Contain("## Page Basic Information");
                section.Should().Contain("Page URL");
                section.Should().Contain("## Steps to Access the Page");
            }
        }

        [Test]
        public async Task OneFormaKnowledge_ShouldBeInjectedIntoSysPrompt_ReplacesDifyContextVariable()
        {
            var provider = new OneFormaKnowledgeProvider();
            var context = await provider.GetKnowledgeAsync(0);
            var sysPrompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            sysPrompt.Should().Contain("{{#context#}}");
            var filledPrompt = sysPrompt.Replace("{{#context#}}", context);
            filledPrompt.Should().Contain("Login Page");
            filledPrompt.Should().Contain("Dashboard Page");
            filledPrompt.Should().NotContain("{{#context#}}");
        }

        #endregion

        #region KnowledgeProviderFactory 路由测试

        [Test]
        public void KnowledgeProviderFactory_OneForma_ShouldReturnOneFormaProvider()
        {
            var provider = KnowledgeProviderFactory.GetProvider("oneforma");
            provider.Should().BeOfType<OneFormaKnowledgeProvider>();
        }

        [Test]
        public void KnowledgeProviderFactory_OneForma_CaseInsensitive()
        {
            var provider = KnowledgeProviderFactory.GetProvider("OneForma");
            provider.Should().BeOfType<OneFormaKnowledgeProvider>();
        }

        [Test]
        public void KnowledgeProviderFactory_Flow_ShouldReturnDatabaseProvider()
        {
            var provider = KnowledgeProviderFactory.GetProvider("flow");
            provider.Should().BeOfType<DatabaseKnowledgeProvider>();
        }

        [Test]
        public void KnowledgeProviderFactory_Intune_ShouldReturnDatabaseProvider()
        {
            var provider = KnowledgeProviderFactory.GetProvider("intune");
            provider.Should().BeOfType<DatabaseKnowledgeProvider>();
        }

        [Test]
        public void KnowledgeProviderFactory_UnknownProject_ShouldReturnDatabaseProvider()
        {
            var provider = KnowledgeProviderFactory.GetProvider("unknown-project");
            provider.Should().BeOfType<DatabaseKnowledgeProvider>();
        }

        [Test]
        public void KnowledgeProviderFactory_NullProject_ShouldReturnDatabaseProvider()
        {
            var provider = KnowledgeProviderFactory.GetProvider(null);
            provider.Should().BeOfType<DatabaseKnowledgeProvider>();
        }

        #endregion
    }
}
