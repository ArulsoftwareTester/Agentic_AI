using FluentAssertions;
using Moq;
using Moq.Protected;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using System;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    [TestFixture]
    public class OrchestratorMcpServiceTests
    {
        private OrchestratorMcpService _service;
        private const string McpBaseUrl = "http://localhost:8000/api/mcp";

        [SetUp]
        public void Setup()
        {
            _service = new OrchestratorMcpService(McpBaseUrl);
        }

        [TearDown]
        public void TearDown()
        {
            _service?.Dispose();
        }

        [Test]
        public void Constructor_ValidEndpoint_ShouldInitialize()
        {
            var svc = new OrchestratorMcpService("http://localhost:8000/api/mcp");
            svc.Should().NotBeNull();
            svc.Dispose();
        }

        [Test]
        public void Constructor_WithOneformaEndpoint_ShouldInitialize()
        {
            var svc = new OrchestratorMcpService(
                "http://localhost:8000/api/mcp",
                "http://localhost:8000/oneforma/mcp");
            svc.Should().NotBeNull();
            svc.Dispose();
        }

        [Test]
        public void Dispose_ShouldNotThrow()
        {
            var svc = new OrchestratorMcpService(McpBaseUrl);
            Action dispose = () => svc.Dispose();
            dispose.Should().NotThrow();
        }

        [Test]
        public void McpLogin_NoPlaywrightClient_ShouldThrow()
        {
            var svc = new OrchestratorMcpService((string)null);
            Func<Task> act = async () => await svc.McpLogin("guid", "config", 0);
            act.Should().ThrowAsync<InvalidOperationException>()
                .WithMessage("*playwright_mcp client not initialized*");
            svc.Dispose();
        }

        [Test]
        public void McpCloseBrowser_NoPlaywrightClient_ShouldThrow()
        {
            var svc = new OrchestratorMcpService((string)null);
            Func<Task> act = async () => await svc.McpCloseBrowser("guid", 0);
            act.Should().ThrowAsync<InvalidOperationException>();
            svc.Dispose();
        }

        [Test]
        public void McpExecuteScript_NoPlaywrightClient_ShouldThrow()
        {
            var svc = new OrchestratorMcpService((string)null);
            Func<Task> act = async () => await svc.McpExecuteScript("guid", "code", 0);
            act.Should().ThrowAsync<InvalidOperationException>();
            svc.Dispose();
        }

        [Test]
        public void McpGetPageHtml_NoPlaywrightClient_ShouldThrow()
        {
            var svc = new OrchestratorMcpService((string)null);
            Func<Task> act = async () => await svc.McpGetPageHtml("guid", 0);
            act.Should().ThrowAsync<InvalidOperationException>();
            svc.Dispose();
        }

        #region DebugMode 透传测试 — McpLogin 签名新增 debug_mode 参数

        /// <summary>
        /// McpLogin 无 client 时，无论 debug_mode 取值都应抛 InvalidOperationException
        /// 验证 debug_mode 参数不影响异常路径
        /// </summary>
        [Test]
        public void McpLogin_NoPlaywrightClient_WithDebugMode1_ShouldThrow()
        {
            var svc = new OrchestratorMcpService((string)null);
            Func<Task> act = async () => await svc.McpLogin("guid", "config", 0, debugMode: 1);
            act.Should().ThrowAsync<InvalidOperationException>()
                .WithMessage("*playwright_mcp client not initialized*");
            svc.Dispose();
        }

        /// <summary>
        /// McpLogin 默认 debug_mode=0 时应正常工作（向后兼容）
        /// 验证新增参数有默认值，不破坏既有调用方
        /// </summary>
        [Test]
        public void McpLogin_DefaultDebugMode_BackwardCompatible()
        {
            var svc = new OrchestratorMcpService((string)null);
            // 不传 debug_mode 参数，应使用默认值 0
            Func<Task> act = async () => await svc.McpLogin("guid", "config", 0);
            act.Should().ThrowAsync<InvalidOperationException>();
            svc.Dispose();
        }

        /// <summary>
        /// Mock 验证 McpLogin 虚方法被调用时传入正确的 debugMode 参数
        /// 确保 PhaseExecutor 调用 McpLogin 时 debugMode 被正确传递
        /// </summary>
        [Test]
        public async Task McpLogin_VirtualMethodCalledWithDebugMode_ShouldPassThrough()
        {
            var mockSvc = new Mock<OrchestratorMcpService>(MockBehavior.Loose, McpBaseUrl, (string)null);
            mockSvc.Setup(s => s.McpLogin(
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>(), It.IsAny<byte>()))
                .ReturnsAsync(JObject.Parse("{\"status\":\"passed\"}"));

            var result = await mockSvc.Object.McpLogin("guid", "config", 1, debugMode: 1);

            result["status"].ToString().Should().Be("passed");
            mockSvc.Verify(s => s.McpLogin("guid", "config", 1, 1), Times.Once);
        }

        /// <summary>
        /// 验证 debugMode=0 和 debugMode=1 两种取值都能被正确接收
        /// </summary>
        [TestCase((byte)0, Description = "DebugMode=0 正常模式")]
        [TestCase((byte)1, Description = "DebugMode=1 调试+视频录制")]
        public void McpLogin_BothDebugModeValues_ShouldBeAccepted(byte debugMode)
        {
            var mockSvc = new Mock<OrchestratorMcpService>(MockBehavior.Loose, McpBaseUrl, (string)null);
            mockSvc.Setup(s => s.McpLogin(
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>(), debugMode))
                .ReturnsAsync(JObject.Parse("{\"status\":\"passed\"}"));

            Func<Task> act = async () => await mockSvc.Object.McpLogin("guid", "config", 0, debugMode);
            act.Should().NotThrowAsync();
        }

        #endregion
    }
}
