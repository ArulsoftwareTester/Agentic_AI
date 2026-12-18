using FluentAssertions;
using Moq;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using System;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// IToolDefinitionProvider 窄接口测试
    ///
    /// 验证 4 层纵深防御的层级 1（架构层 DI 隔离）：
    ///   - IToolDefinitionProvider 只暴露 GetToolDefinitionsAsync
    ///   - OrchestratorMcpService 显式实现该接口
    ///   - PrefetchLayer1Router 通过此接口隔离 MCP 执行类方法
    /// </summary>
    [TestFixture]
    public class IToolDefinitionProviderTests
    {
        [Test]
        public void IToolDefinitionProvider_ShouldHaveSingleMethod_GetToolDefinitionsAsync()
        {
            // 契约验证：接口只暴露一个方法，确保窄接口设计
            var interfaceType = typeof(IToolDefinitionProvider);
            var methods = interfaceType.GetMethods();

            methods.Length.Should().Be(1, "窄接口应只暴露一个方法");
            methods[0].Name.Should().Be("GetToolDefinitionsAsync");
            methods[0].ReturnType.Should().Be(typeof(Task<JArray>));
        }

        [Test]
        public async Task MockToolDefProvider_CanReturnJArray()
        {
            // 验证 mock 行为符合契约
            var mock = new Mock<IToolDefinitionProvider>();
            var expectedTools = new JArray(
                JObject.Parse(@"{""name"":""tool1""}"),
                JObject.Parse(@"{""name"":""tool2""}")
            );
            mock.Setup(t => t.GetToolDefinitionsAsync()).ReturnsAsync(expectedTools);

            var result = await mock.Object.GetToolDefinitionsAsync();

            result.Should().NotBeNull();
            result.Count.Should().Be(2);
            result[0]["name"].ToString().Should().Be("tool1");
            result[1]["name"].ToString().Should().Be("tool2");
        }

        [Test]
        public void IToolDefinitionProvider_CanBeAssignedByOrchestratorMcpService()
        {
            // 编译期契约：OrchestratorMcpService 实现了 IToolDefinitionProvider
            // 此测试是契约文档：如果未来有人移除 OrchestratorMcpService 的接口实现，
            // 这里会编译失败，提醒开发者重新审视架构层防御
            Type serviceType = typeof(OrchestratorMcpService);
            Type interfaceType = typeof(IToolDefinitionProvider);

            interfaceType.IsAssignableFrom(serviceType)
                .Should().BeTrue(
                    "OrchestratorMcpService 必须实现 IToolDefinitionProvider，" +
                    "否则 PrefetchLayer1Router 无法通过窄接口获取工具定义");
        }

        [Test]
        public void IToolDefinitionProvider_Namespace_ShouldBeInOrchestrator()
        {
            // 确保接口位于 Orchestrator 命名空间，与 PrefetchLayer1Router 同一程序集
            typeof(IToolDefinitionProvider).Namespace
                .Should().Be("YiSha.Business.AIMCPPlaywright.Orchestrator");
        }
    }
}
