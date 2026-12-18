using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P2: OrchestratorStepExecutor.BuildGapAuditClueAsync 单元测试。
    ///
    /// 覆盖点：
    ///   - projectId=0 时返回空字符串（不启用 P2）
    ///   - CapabilityGap 无数据时返回空字符串
    ///   - 有数据时格式化为 [KnownGaps] 前缀
    ///   - 整体 500 字符截断 + ...(truncated)
    ///   - BLL 异常被吞掉返回空字符串
    /// </summary>
    [TestFixture]
    public class BuildGapAuditClueTests
    {
        /// <summary>
        /// 辅助：构造一个仅用于测试 BuildGapAuditClueAsync 的 executor。
        /// 通过 internal 构造函数注入 mock 依赖，其余依赖传 null（仅 BuildGapAuditClue 不会用到它们）。
        /// </summary>
        private OrchestratorStepExecutor CreateExecutorWithGapBll(CapabilityGapBLL gapBll)
        {
            return new OrchestratorStepExecutor(
                mcpService: null,
                openAiService: null,
                resultService: null,
                executionTraceBll: null,
                debugBll: null,
                webApiBaseUrl: null,
                capabilityGapBll: gapBll);
        }

        /// <summary>
        /// 通过 ExecuteAllStepsAsync 调用前不能直接调用 BuildGapAuditClueAsync（_projectId=0 默认），
        /// 需要先设置 _projectId。但 _projectId 是 private field，无法直接赋值。
        /// 这里改用反射设置 _projectId。
        /// </summary>
        private void SetProjectId(OrchestratorStepExecutor executor, long projectId)
        {
            var field = typeof(OrchestratorStepExecutor).GetField(
                "_projectId",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance);
            field.Should().NotBeNull("_projectId field should exist");
            field.SetValue(executor, projectId);
        }

        [Test]
        public async Task BuildGapAuditClueAsync_ProjectIdZero_ShouldReturnEmpty()
        {
            /* projectId=0 时不应查 CapabilityGapBLL，直接返回空 */
            var gapBllMock = new Mock<CapabilityGapBLL>();
            var executor = CreateExecutorWithGapBll(gapBllMock.Object);
            /* 不设置 _projectId，保持默认 0 */

            var result = await executor.BuildGapAuditClueAsync();

            result.Should().BeEmpty();
            gapBllMock.Verify(
                b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()),
                Times.Never,
                "projectId=0 时不应调用 CapabilityGapBLL");
        }

        [Test]
        public async Task BuildGapAuditClueAsync_NoGapData_ShouldReturnEmpty()
        {
            /* CapabilityGapBLL 返回空字符串 → 方法返回空字符串 */
            var gapBllMock = new Mock<CapabilityGapBLL>();
            gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync("");

            var executor = CreateExecutorWithGapBll(gapBllMock.Object);
            SetProjectId(executor, 42);

            var result = await executor.BuildGapAuditClueAsync();

            result.Should().BeEmpty();
            gapBllMock.Verify(
                b => b.GetAuditClueForPromptAsync("pid_42", null, null, 3),
                Times.Once);
        }

        [Test]
        public async Task BuildGapAuditClueAsync_WithGapData_ShouldWrapAsKnownGapsPrefix()
        {
            /* 有 Gap 数据时应包装为 [KnownGaps] 前缀 */
            var gapBllMock = new Mock<CapabilityGapBLL>();
            gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync("[context=form, action=fill] Timeout 5000ms (count=3)");

            var executor = CreateExecutorWithGapBll(gapBllMock.Object);
            SetProjectId(executor, 1);

            var result = await executor.BuildGapAuditClueAsync();

            result.Should().StartWith("[KnownGaps] Avoid these known failure patterns:");
            result.Should().Contain("Timeout 5000ms");
            result.Should().Contain("(count=3)");
        }

        [Test]
        public async Task BuildGapAuditClueAsync_LongOutput_ShouldTruncateAt500Chars()
        {
            /* 整体超 500 字符应截断加 ...(truncated) */
            var longClue = new string('a', 600);
            var gapBllMock = new Mock<CapabilityGapBLL>();
            gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync(longClue);

            var executor = CreateExecutorWithGapBll(gapBllMock.Object);
            SetProjectId(executor, 1);

            var result = await executor.BuildGapAuditClueAsync();

            result.Length.Should().BeLessOrEqualTo(500, "整体不应超过 500 字符");
            result.Should().EndWith("...(truncated)");
        }

        [Test]
        public async Task BuildGapAuditClueAsync_BllThrows_ShouldReturnEmpty()
        {
            /* CapabilityGapBLL 抛异常应被吞掉，返回空字符串 */
            var gapBllMock = new Mock<CapabilityGapBLL>();
            gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ThrowsAsync(new System.Exception("db connection lost"));

            var executor = CreateExecutorWithGapBll(gapBllMock.Object);
            SetProjectId(executor, 1);

            var result = await executor.BuildGapAuditClueAsync();
            result.Should().BeEmpty("异常应被吞掉，不传播");
        }

        [Test]
        public async Task BuildGapAuditClueAsync_WhitespaceOnly_ShouldReturnEmpty()
        {
            /* CapabilityGapBLL 返回纯空白应视为无数据，返回空字符串 */
            var gapBllMock = new Mock<CapabilityGapBLL>();
            gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ReturnsAsync("   \n  \n  ");

            var executor = CreateExecutorWithGapBll(gapBllMock.Object);
            SetProjectId(executor, 1);

            var result = await executor.BuildGapAuditClueAsync();
            result.Should().BeEmpty();
        }

        [Test]
        public async Task BuildGapAuditClueAsync_ProjectKey_ShouldUsePidPrefix()
        {
            /* 验证 projectKey 格式为 "pid_{projectId}" */
            string capturedProjectKey = null;
            var gapBllMock = new Mock<CapabilityGapBLL>();
            gapBllMock
                .Setup(b => b.GetAuditClueForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .Returns<string, string, string, int>((pk, ctx, ep, topN) =>
                {
                    capturedProjectKey = pk;
                    return Task.FromResult("");
                });

            var executor = CreateExecutorWithGapBll(gapBllMock.Object);
            SetProjectId(executor, 777);

            await executor.BuildGapAuditClueAsync();

            capturedProjectKey.Should().Be("pid_777");
        }
    }
}
