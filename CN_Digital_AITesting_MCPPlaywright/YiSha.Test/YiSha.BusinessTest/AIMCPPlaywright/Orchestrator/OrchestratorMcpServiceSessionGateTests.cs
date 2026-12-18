using FluentAssertions;
using Moq;
using Moq.Protected;
using NUnit.Framework;
using System;
using System.Collections.Concurrent;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Unit tests for GetSessionStatusAsync (diagnostics) and source-contract
    /// tests verifying EnsureSessionAsync removal.
    ///
    /// Spec: single-owner-session-lifecycle/spec.md Change 6 — Remove Session Gate
    /// Self-Healing. EnsureSessionAsync (the auto-rebuild method) was removed from
    /// OrchestratorMcpService. GetSessionStatusAsync is retained for diagnostics and
    /// Phase2 post-login verification.
    ///
    /// Test strategy:
    ///   - GetSessionStatusAsync tests (1-5): use the REAL method with a mocked
    ///     McpProtocolClient injected via reflection into _perCasePlaywrightClients.
    ///     This tests the actual MCP response parsing and exception handling.
    ///   - Source-contract test: reads OrchestratorMcpService.cs source and asserts
    ///     EnsureSessionAsync is NOT present (consistent with
    ///     GhostCleanupSessionReleaseTests.cs pattern).
    /// </summary>
    [TestFixture]
    public class OrchestratorMcpServiceSessionGateTests
    {
        private const string McpEndpoint = "http://localhost:8002/api/mcp";

        #region ── GetSessionStatusAsync: parsing and exception handling ──

        /// <summary>
        /// GetSessionStatusAsync should parse exists=true from the MCP response
        /// payload and return true.
        ///
        /// MCP response format:
        ///   { "result": { "content": [ { "text": "{\"exists\":true,...}" } ] } }
        /// ExtractContentJson unwraps the text, then we read the "exists" field.
        /// </summary>
        [Test]
        public async Task GetSessionStatusAsync_ExistsTrue_ParsesCorrectly()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);
            var dict = GetPerCaseClientsDict(svc);

            var client = CreateMockedClient(
                "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"content\":[{\"type\":\"text\",\"text\":\"{\\\"exists\\\":true,\\\"age_seconds\\\":42,\\\"last_access\\\":\\\"2026-08-10T12:00:00Z\\\"}\"}]}}");
            dict["guid-exists"] = client;

            var result = await svc.GetSessionStatusAsync("guid-exists");

            result.Should().BeTrue(
                "exists=true in the MCP response payload must be parsed as true");
            svc.Dispose();
        }

        /// <summary>
        /// GetSessionStatusAsync should parse exists=false and return false.
        /// This is the expected response when session_pool has no entry for
        /// the given runGuid (e.g., after Python process restart).
        /// </summary>
        [Test]
        public async Task GetSessionStatusAsync_ExistsFalse_ParsesCorrectly()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);
            var dict = GetPerCaseClientsDict(svc);

            var client = CreateMockedClient(
                "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"content\":[{\"type\":\"text\",\"text\":\"{\\\"exists\\\":false,\\\"age_seconds\\\":0,\\\"last_access\\\":null}\"}]}}");
            dict["guid-missing"] = client;

            var result = await svc.GetSessionStatusAsync("guid-missing");

            result.Should().BeFalse(
                "exists=false in the MCP response payload must be parsed as false");
            svc.Dispose();
        }

        /// <summary>
        /// GetSessionStatusAsync must NEVER throw — on any exception from the MCP
        /// call, it returns false so the caller (OrchestratorStepExecutor Session
        /// Gate) can decide to fail the step.
        ///
        /// This test uses a mock that returns a response without "result" field,
        /// causing CallToolAsync to throw InvalidOperationException. CallMcpToolWithRetry
        /// retries 3 times (with ~3s total delay from RETRY_DELAY_MS) and then throws.
        /// GetSessionStatusAsync catches the exception and returns false.
        ///
        /// The retry delay is acceptable for this test — it tests a critical
        /// contract: the gate must never throw, only return false.
        /// </summary>
        [Test]
        public async Task GetSessionStatusAsync_Exception_ReturnsFalse()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);
            var dict = GetPerCaseClientsDict(svc);

            /* Response without "result" field → CallToolAsync throws
             * InvalidOperationException("...no 'result' field..."). This is NOT
             * a session error (IsSessionError returns false), so CallMcpToolWithRetry
             * retries MCP_MAX_RETRIES=3 times with delays, then throws. */
            var client = CreateMockedClient("{\"jsonrpc\":\"2.0\",\"id\":1}");
            dict["guid-exc"] = client;

            var result = await svc.GetSessionStatusAsync("guid-exc");

            result.Should().BeFalse(
                "exception from MCP call must return false, never throw — " +
                "the gate contract is that callers can safely call this method " +
                "and decide to fail the step based on the bool result");
            svc.Dispose();
        }

        /// <summary>
        /// GetSessionStatusAsync with empty runGuid should return false immediately
        /// without making any MCP call (no client created in _perCasePlaywrightClients).
        /// </summary>
        [Test]
        public async Task GetSessionStatusAsync_EmptyRunGuid_ReturnsFalse()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);

            var result = await svc.GetSessionStatusAsync("");

            result.Should().BeFalse(
                "empty runGuid must return false immediately (guard clause)");

            /* Verify no MCP call was made — no client should exist in the dictionary */
            var dict = GetPerCaseClientsDict(svc);
            dict.Should().BeEmpty(
                "no MCP call should be made for empty runGuid");

            svc.Dispose();
        }

        /// <summary>
        /// GetSessionStatusAsync with null endpoint should return false (no client
        /// available). This tests the null-client guard path.
        /// </summary>
        [Test]
        public async Task GetSessionStatusAsync_NullEndpoint_ReturnsFalse()
        {
            var svc = new OrchestratorMcpService((string)null);

            var result = await svc.GetSessionStatusAsync("some-guid");

            result.Should().BeFalse(
                "null endpoint → GetOrCreatePlaywrightClient returns null → " +
                "GetSessionStatusAsync returns false (no throw)");
            svc.Dispose();
        }

        #endregion

        #region ── Change 6: EnsureSessionAsync removed (source-contract) ──

        /// <summary>
        /// EnsureSessionAsync method must NOT exist in OrchestratorMcpService.cs.
        /// Spec: single-owner-session-lifecycle/spec.md Change 6 — the auto-rebuild
        /// method was removed. Session missing is now a hard fail, not self-healed.
        /// </summary>
        [Test]
        public void EnsureSessionAsync_Method_Removed_From_McpService()
        {
            string sourcePath = ResolveMcpServicePath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"OrchestratorMcpService.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().NotContain("EnsureSessionAsync",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "EnsureSessionAsync (the auto-rebuild method) must be removed from " +
                "OrchestratorMcpService. Session missing is a hard fail, not " +
                "self-healed by rebuilding via McpLogin.");
        }

        /// <summary>
        /// GetSessionStatusAsync method must still exist in OrchestratorMcpService.cs.
        /// It is retained for diagnostics and Phase2 post-login verification.
        /// </summary>
        [Test]
        public void GetSessionStatusAsync_Method_Still_Exists_In_McpService()
        {
            string sourcePath = ResolveMcpServicePath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"OrchestratorMcpService.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("GetSessionStatusAsync",
                "Spec: single-owner-session-lifecycle/spec.md Change 6 — " +
                "GetSessionStatusAsync is retained for diagnostics. " +
                "Only EnsureSessionAsync (the rebuild method) was removed.");

            source.Should().Contain("McpLogin",
                "McpLogin must still exist (used by Phase2_Login, not removed).");
        }

        #endregion

        #region ── Helpers (same pattern as PerCaseMcpClientTests) ──

        /// <summary>
        /// Access the private _perCasePlaywrightClients dictionary via reflection.
        /// Used to inject mocked McpProtocolClient instances for testing.
        /// </summary>
        private static ConcurrentDictionary<string, McpProtocolClient> GetPerCaseClientsDict(
            OrchestratorMcpService svc)
        {
            var field = typeof(OrchestratorMcpService).GetField(
                "_perCasePlaywrightClients",
                BindingFlags.NonPublic | BindingFlags.Instance);
            return (ConcurrentDictionary<string, McpProtocolClient>)field.GetValue(svc);
        }

        /// <summary>
        /// Inject a mock HttpMessageHandler into a McpProtocolClient's _httpClient
        /// field via reflection. The mock HttpClient has BaseAddress set so relative
        /// URI requests ("") resolve correctly.
        /// </summary>
        private static void InjectMockHttpClient(McpProtocolClient client, HttpMessageHandler handler)
        {
            var httpClientField = typeof(McpProtocolClient).GetField(
                "_httpClient", BindingFlags.NonPublic | BindingFlags.Instance);
            httpClientField.SetValue(client, new HttpClient(handler)
            {
                BaseAddress = new Uri(McpEndpoint)
            });
        }

        /// <summary>
        /// Create a McpProtocolClient with a mock HttpMessageHandler that returns
        /// the same JSON response for every request. Used for tests that don't need
        /// per-request sequencing.
        /// </summary>
        private static McpProtocolClient CreateMockedClient(string jsonResponse)
        {
            var handlerMock = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            handlerMock.Protected()
                .Setup<Task<HttpResponseMessage>>(
                    "SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(),
                    ItExpr.IsAny<CancellationToken>())
                .ReturnsAsync(MakeOkResponse(jsonResponse));

            var client = new McpProtocolClient(McpEndpoint, "playwright_mcp", 1);
            InjectMockHttpClient(client, handlerMock.Object);
            return client;
        }

        /// <summary>
        /// Build an HTTP 200 response with application/json content.
        /// </summary>
        private static HttpResponseMessage MakeOkResponse(string jsonBody)
        {
            return new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(jsonBody, Encoding.UTF8, "application/json")
            };
        }

        private static string ResolveMcpServicePath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                "OrchestratorMcpService.cs");
        }

        #endregion
    }
}
