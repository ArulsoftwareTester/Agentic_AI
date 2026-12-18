using FluentAssertions;
using Moq;
using Moq.Protected;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using System;
using System.Collections.Concurrent;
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
    /// P-PerCaseClient: unit tests for per-case McpProtocolClient isolation.
    ///
    /// Root cause (runGuid=1b3be637 batch run 2026-08-08): OrchestratorMcpService
    /// was a singleton with ONE shared McpProtocolClient whose mutable _sessionId
    /// raced across concurrent cases → 58 of 63 cases failed with "Session does
    /// not exist".
    ///
    /// Fix: each case gets its own McpProtocolClient via GetOrCreatePlaywrightClient(runGuid),
    /// disposed via ReleaseCaseClient(runGuid) in ExecuteCaseAsync's finally block.
    ///
    /// These tests verify:
    ///   1. Different runGuids get different McpProtocolClient instances
    ///   2. Same runGuid gets the same client (idempotent)
    ///   3. ReleaseCaseClient disposes and removes the client
    ///   4. Null endpoint returns null (no client created)
    ///   5. CallToolAsync throws on response without "result" field (defensive check)
    /// </summary>
    [TestFixture]
    public class PerCaseMcpClientTests
    {
        private const string McpEndpoint = "http://localhost:8002/api/mcp";

        [Test]
        public async Task MobileDeadline_IsTransportMetadata_NotAnIntentArgument()
        {
            var deadline = DateTimeOffset.UtcNow.AddMinutes(35);
            JObject toolRequest = null;
            var handler = new Mock<HttpMessageHandler>();
            handler.Protected()
                .Setup<Task<HttpResponseMessage>>("SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(), ItExpr.IsAny<CancellationToken>())
                .Returns(async (HttpRequestMessage request, CancellationToken token) =>
                {
                    var body = JObject.Parse(await request.Content.ReadAsStringAsync());
                    if ((string)body["method"] == "tools/call")
                        toolRequest = body;
                    return MakeOkResponse("{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{}}");
                });
            using var client = new McpProtocolClient(McpEndpoint, "mobile-test", 36,
                stepDeadlineUtc: deadline);
            InjectMockHttpClient(client, handler.Object);
            await client.CallToolAsync("structured_intent_executor",
                new System.Collections.Generic.Dictionary<string, object> { ["intent"] = "{}" });

            ((long)toolRequest["params"]["_meta"]["step_deadline_unix_ms"])
                .Should().Be(deadline.ToUnixTimeMilliseconds());
            ((JObject)toolRequest["params"]["arguments"]).Properties()
                .Should().ContainSingle().Which.Name.Should().Be("intent");
        }

        [Test]
        public async Task MobileCancellation_StopsInFlightToolHttpRequest()
        {
            using var cancellation = new CancellationTokenSource();
            var started = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
            var handler = new Mock<HttpMessageHandler>();
            handler.Protected()
                .Setup<Task<HttpResponseMessage>>("SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(), ItExpr.IsAny<CancellationToken>())
                .Returns(async (HttpRequestMessage request, CancellationToken token) =>
                {
                    var body = JObject.Parse(await request.Content.ReadAsStringAsync());
                    if ((string)body["method"] == "tools/call")
                    {
                        started.TrySetResult(true);
                        await Task.Delay(TimeSpan.FromSeconds(10), token);
                    }
                    return MakeOkResponse("{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{}}");
                });
            using var client = new McpProtocolClient(McpEndpoint, "mobile-test", 36, cancellation.Token);
            InjectMockHttpClient(client, handler.Object);
            var pending = client.CallToolAsync("structured_intent_executor",
                new System.Collections.Generic.Dictionary<string, object>());
            await started.Task.WaitAsync(TimeSpan.FromSeconds(3));
            cancellation.Cancel();
            Func<Task> wait = () => pending;
            await wait.Should().ThrowAsync<OperationCanceledException>();
        }

        [Test]
        public async Task MobileStepScopes_IsolateConcurrentCancellationAndExpiredBudgets()
        {
            using var service = new OrchestratorMcpService(McpEndpoint, McpEndpoint);
            using var canceled = new CancellationTokenSource();
            canceled.Cancel();

            async Task<OperationCanceledException> Call(DateTimeOffset deadline, CancellationToken token)
            {
                using var scope = service.BeginMobileStep(deadline, token);
                await Task.Yield();
                try
                {
                    await service.CallOneFormaToolAsync("structured_intent_executor",
                        new System.Collections.Generic.Dictionary<string, object>());
                    Assert.Fail("Canceled or expired mobile scope must not dispatch a request");
                    return null;
                }
                catch (OperationCanceledException exception)
                {
                    return exception;
                }
            }

            var results = await Task.WhenAll(
                Call(DateTimeOffset.UtcNow.AddMinutes(35), canceled.Token),
                Call(DateTimeOffset.UtcNow.AddSeconds(-1), CancellationToken.None));
            results[0].CancellationToken.Should().Be(canceled.Token);
            results[1].Message.Should().Contain("deadline already expired");
        }

        #region ── Per-case client isolation ──

        /// <summary>
        /// Two different runGuids must get different McpProtocolClient instances.
        /// This is the core fix: _sessionId is isolated per case.
        /// </summary>
        [Test]
        public void DifferentRunGuids_GetDifferentClientInstances()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);

            // Trigger client creation for two different runGuids via McpLogin.
            // McpLogin will throw (no real server), but the client is already
            // created in the dictionary before the HTTP call.
            try { _ = svc.McpLogin("guid-A", "config", 0); } catch { }
            try { _ = svc.McpLogin("guid-B", "config", 0); } catch { }

            var dict = GetPerCaseClientsDict(svc);

            dict.Should().ContainKey("guid-A", "client A should exist after McpLogin");
            dict.Should().ContainKey("guid-B", "client B should exist after McpLogin");

            var clientA = dict["guid-A"];
            var clientB = dict["guid-B"];

            clientA.Should().NotBeSameAs(clientB,
                "different runGuids MUST get different McpProtocolClient instances " +
                "to isolate _sessionId across concurrent batch-run cases");

            svc.Dispose();
        }

        /// <summary>
        /// Same runGuid must get the same McpProtocolClient on repeated calls.
        /// GetOrCreatePlaywrightClient is idempotent per runGuid.
        /// </summary>
        [Test]
        public void SameRunGuid_GetsSameClientInstance()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);

            try { _ = svc.McpLogin("guid-same", "config", 0); } catch { }
            try { _ = svc.McpGetPageHtml("guid-same", 0); } catch { }
            try { _ = svc.McpExecuteScript("guid-same", "code", 0); } catch { }

            var dict = GetPerCaseClientsDict(svc);

            dict.Should().ContainKey("guid-same");
            dict["guid-same"].Should().NotBeNull();

            // Verify only ONE client was created for this runGuid (not 3)
            dict.Count.Should().Be(1,
                "same runGuid should reuse the same client instance, not create duplicates");

            svc.Dispose();
        }

        /// <summary>
        /// ReleaseCaseClient should dispose and remove the client for the given runGuid.
        /// Other clients must remain unaffected.
        /// </summary>
        [Test]
        public void ReleaseCaseClient_DisposesAndRemovesOnlyTargetRunGuid()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);

            // Create clients for two runGuids
            try { _ = svc.McpLogin("guid-A", "config", 0); } catch { }
            try { _ = svc.McpLogin("guid-B", "config", 0); } catch { }

            var dict = GetPerCaseClientsDict(svc);
            dict.Count.Should().Be(2, "both clients should exist before release");

            // Release client A
            svc.ReleaseCaseClient("guid-A");

            dict.Should().NotContainKey("guid-A", "released client should be removed");
            dict.Should().ContainKey("guid-B", "unrelated client should remain");

            svc.Dispose();
        }

        /// <summary>
        /// ReleaseCaseClient with unknown runGuid should be a no-op (no throw).
        /// </summary>
        [Test]
        public void ReleaseCaseClient_UnknownRunGuid_DoesNotThrow()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);

            Action act = () => svc.ReleaseCaseClient("nonexistent-guid");
            act.Should().NotThrow();

            svc.Dispose();
        }

        /// <summary>
        /// ReleaseCaseClient with null/empty runGuid should be a no-op.
        /// </summary>
        [Test]
        public void ReleaseCaseClient_NullOrEmpty_DoesNotThrow()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);

            svc.ReleaseCaseClient(null);
            svc.ReleaseCaseClient("");
            svc.ReleaseCaseClient("   ");

            // Should not throw — just returns early
            svc.Dispose();
        }

        #endregion

        #region ── Null endpoint ──

        /// <summary>
        /// When playwright endpoint is null, all MCP methods should handle gracefully
        /// (throw InvalidOperationException for login/execute/get_html, return skip/error
        /// JObject for close_browser/recording/audit).
        /// </summary>
        [Test]
        public void NullEndpoint_McpLogin_ThrowsInvalidOperationException()
        {
            var svc = new OrchestratorMcpService((string)null);

            Func<Task> act = async () => await svc.McpLogin("guid", "config", 0);
            act.Should().ThrowAsync<InvalidOperationException>()
                .WithMessage("*playwright_mcp client not initialized*");

            svc.Dispose();
        }

        [Test]
        public void NullEndpoint_McpCloseBrowser_ReturnsSkipped()
        {
            var svc = new OrchestratorMcpService((string)null);

            var result = svc.McpCloseBrowser("guid", 0).Result;

            result["status"]?.ToString().Should().Be("skipped");

            svc.Dispose();
        }

        [Test]
        public void NullEndpoint_McpStartRecording_ReturnsError()
        {
            var svc = new OrchestratorMcpService((string)null);

            var result = svc.McpStartRecording("guid").Result;

            result["status"]?.ToString().Should().Be("error");

            svc.Dispose();
        }

        [Test]
        public void NullEndpoint_McpAuditDom_ReturnsSkipped()
        {
            var svc = new OrchestratorMcpService((string)null);

            var result = svc.McpAuditDom("guid").Result;

            result["status"]?.ToString().Should().Be("skipped");

            svc.Dispose();
        }

        #endregion

        #region ── CallToolAsync defensive check (response without "result") ──

        /// <summary>
        /// CallToolAsync should throw InvalidOperationException when the response
        /// has neither "result" nor "error" — prevents silent false-pass.
        ///
        /// Evidence: runGuid=1b3be637 — McpLogin returned empty JObject (no result/error),
        /// Phase2 wrote "Browser opened" without checking → Step1 "Session does not exist".
        /// </summary>
        [Test]
        public void CallToolAsync_ResponseWithoutResult_ThrowsInvalidOperationException()
        {
            // Mock HttpMessageHandler to return a response with no "result" field.
            // Use Loose behavior so Dispose(True) doesn't need an explicit setup.
            var handlerMock = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            handlerMock.Protected()
                .Setup<Task<HttpResponseMessage>>(
                    "SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(),
                    ItExpr.IsAny<CancellationToken>())
                .ReturnsAsync(new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(
                        "{\"jsonrpc\":\"2.0\",\"id\":1}",
                        Encoding.UTF8,
                        "application/json")
                });

            var client = new McpProtocolClient(McpEndpoint, "playwright_mcp_test", 1);

            // Inject mock HttpClient via reflection (replace _httpClient field).
            // Must set BaseAddress because SendRequestAsync uses relative URI ("").
            var httpClientField = typeof(McpProtocolClient).GetField(
                "_httpClient",
                BindingFlags.NonPublic | BindingFlags.Instance);
            httpClientField.SetValue(client, new HttpClient(handlerMock.Object)
            {
                BaseAddress = new Uri(McpEndpoint)
            });

            Func<Task> act = async () => await client.CallToolAsync("login",
                new System.Collections.Generic.Dictionary<string, object>
                {
                    ["browser_id"] = "test-guid"
                });

            act.Should().ThrowAsync<InvalidOperationException>()
                .WithMessage("*no 'result' field*");

            client.Dispose();
        }

        /// <summary>
        /// CallToolAsync should NOT throw when response has a valid "result" field.
        /// Regression guard: the defensive check must not break normal responses.
        /// </summary>
        [Test]
        public async Task CallToolAsync_ResponseWithResult_ReturnsSuccessfully()
        {
            var handlerMock = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            handlerMock.Protected()
                .Setup<Task<HttpResponseMessage>>(
                    "SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(),
                    ItExpr.IsAny<CancellationToken>())
                .ReturnsAsync(new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(
                        "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"content\":[{\"type\":\"text\",\"text\":\"{\\\"status\\\":\\\"success\\\"}\"}]}}",
                        Encoding.UTF8,
                        "application/json")
                });

            var client = new McpProtocolClient(McpEndpoint, "playwright_mcp_test", 1);

            var httpClientField = typeof(McpProtocolClient).GetField(
                "_httpClient",
                BindingFlags.NonPublic | BindingFlags.Instance);
            httpClientField.SetValue(client, new HttpClient(handlerMock.Object)
            {
                BaseAddress = new Uri(McpEndpoint)
            });

            var result = await client.CallToolAsync("login",
                new System.Collections.Generic.Dictionary<string, object>
                {
                    ["browser_id"] = "test-guid"
                });

            result.Should().NotBeNull();
            result.ContainsKey("result").Should().BeTrue(
                "normal response must have a 'result' field");

            client.Dispose();
        }

        #endregion

        #region ── Dispose cleanup ──

        /// <summary>
        /// Dispose should clean up all per-case clients without throwing,
        /// even if some clients fail to dispose.
        /// </summary>
        [Test]
        public void Dispose_WithMultipleClients_DoesNotThrow()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);

            try { _ = svc.McpLogin("guid-1", "config", 0); } catch { }
            try { _ = svc.McpLogin("guid-2", "config", 0); } catch { }
            try { _ = svc.McpLogin("guid-3", "config", 0); } catch { }

            var dict = GetPerCaseClientsDict(svc);
            dict.Count.Should().Be(3, "3 clients should exist before dispose");

            Action dispose = () => svc.Dispose();
            dispose.Should().NotThrow();

            // After dispose, dictionary should be cleared
            dict.Count.Should().Be(0, "all clients should be disposed and cleared");
        }

        #endregion

        #region ── P-StatelessHttp: CallToolAsync re-initializes every call ──

        /// <summary>
        /// P-StatelessHttp: CallToolAsync MUST call InitializeAsync before every
        /// tools/call, not just when _sessionId is null. MCP Server is configured
        /// with stateless_http=True, which terminates the session after each request.
        ///
        /// This test calls CallToolAsync twice and verifies _initializeCount == 2
        /// (one initialize per CallToolAsync). If the old guard
        /// `if (string.IsNullOrEmpty(_sessionId))` were still in place, the count
        /// would be 1 (initialize only on first call).
        /// </summary>
        [Test]
        public async Task CallToolAsync_StatelessMode_ReinitializesEveryCall()
        {
            var handlerMock = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            handlerMock.Protected()
                .Setup<Task<HttpResponseMessage>>(
                    "SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(),
                    ItExpr.IsAny<CancellationToken>())
                .ReturnsAsync(new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(
                        "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"content\":[{\"type\":\"text\",\"text\":\"{\\\"status\\\":\\\"success\\\"}\"}]}}",
                        Encoding.UTF8,
                        "application/json")
                });

            var client = new McpProtocolClient(McpEndpoint, "playwright_mcp_test", 1);
            InjectMockHttpClient(client, handlerMock.Object);

            await client.CallToolAsync("login",
                new System.Collections.Generic.Dictionary<string, object> { ["browser_id"] = "g" });
            await client.CallToolAsync("login",
                new System.Collections.Generic.Dictionary<string, object> { ["browser_id"] = "g" });

            var initCountField = typeof(McpProtocolClient).GetField(
                "_initializeCount", BindingFlags.NonPublic | BindingFlags.Instance);
            var initCount = (int)initCountField.GetValue(client);
            initCount.Should().Be(2,
                "stateless_http mode requires re-initialize before EVERY tools/call " +
                "(one initialize per CallToolAsync invocation)");

            client.Dispose();
        }

        /// <summary>
        /// ListToolsAsync must also re-initialize in stateless mode.
        /// Regression guard: Task 1 changed both CallToolAsync and ListToolsAsync.
        /// </summary>
        [Test]
        public async Task ListToolsAsync_StatelessMode_ReinitializesEveryCall()
        {
            var handlerMock = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            handlerMock.Protected()
                .Setup<Task<HttpResponseMessage>>(
                    "SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(),
                    ItExpr.IsAny<CancellationToken>())
                .ReturnsAsync(new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(
                        "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"tools\":[]}}",
                        Encoding.UTF8,
                        "application/json")
                });

            var client = new McpProtocolClient(McpEndpoint, "playwright_mcp_test", 1);
            InjectMockHttpClient(client, handlerMock.Object);

            await client.ListToolsAsync();
            await client.ListToolsAsync();

            var initCountField = typeof(McpProtocolClient).GetField(
                "_initializeCount", BindingFlags.NonPublic | BindingFlags.Instance);
            var initCount = (int)initCountField.GetValue(client);
            initCount.Should().Be(2,
                "ListToolsAsync must also re-initialize in stateless mode");

            client.Dispose();
        }

        #endregion

        #region ── P-LoginValidation: McpLogin validates response status ──

        /// <summary>
        /// McpLogin must throw when the login tool returns status="error".
        /// Previously, McpLogin returned whatever CallMcpToolWithRetry returned,
        /// even if the tool reported failure → Phase2 proceeded → Step1 failed.
        /// </summary>
        [Test]
        public void McpLogin_ResponseWithStatusError_ThrowsInvalidOperationException()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);
            var dict = GetPerCaseClientsDict(svc);

            var client = CreateMockedClient(
                "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"content\":[{\"type\":\"text\",\"text\":\"{\\\"status\\\":\\\"error\\\",\\\"error\\\":\\\"Invalid credentials\\\"}\"}]}}");
            dict["err-guid"] = client;

            Func<Task> act = async () => await svc.McpLogin("err-guid", "config", 0);

            act.Should().ThrowAsync<InvalidOperationException>()
                .WithMessage("*MCP login tool reported failure*status=error*Invalid credentials*");

            svc.Dispose();
        }

        /// <summary>
        /// McpLogin must throw when status="failed" (alternative failure keyword).
        /// </summary>
        [Test]
        public void McpLogin_ResponseWithStatusFailed_ThrowsInvalidOperationException()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);
            var dict = GetPerCaseClientsDict(svc);

            var client = CreateMockedClient(
                "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"content\":[{\"type\":\"text\",\"text\":\"{\\\"status\\\":\\\"failed\\\",\\\"message\\\":\\\"OTP timeout\\\"}\"}]}}");
            dict["fail-guid"] = client;

            Func<Task> act = async () => await svc.McpLogin("fail-guid", "config", 0);

            act.Should().ThrowAsync<InvalidOperationException>()
                .WithMessage("*MCP login tool reported failure*status=failed*OTP timeout*");

            svc.Dispose();
        }

        /// <summary>
        /// McpLogin must NOT throw when status="success".
        /// Regression guard: validation must not break normal responses.
        /// </summary>
        [Test]
        public async Task McpLogin_ResponseWithStatusSuccess_DoesNotThrow()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);
            var dict = GetPerCaseClientsDict(svc);

            var client = CreateMockedClient(
                "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"content\":[{\"type\":\"text\",\"text\":\"{\\\"status\\\":\\\"success\\\",\\\"browser_id\\\":\\\"ok\\\"}\"}]}}");
            dict["ok-guid"] = client;

            var result = await svc.McpLogin("ok-guid", "config", 0);

            result.Should().NotBeNull();
            svc.Dispose();
        }

        /// <summary>
        /// McpLogin should not throw when the payload can't be parsed as JSON
        /// (backward compatibility with non-JSON MCP servers).
        /// </summary>
        [Test]
        public async Task McpLogin_NonJsonPayload_DoesNotThrow()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);
            var dict = GetPerCaseClientsDict(svc);

            var client = CreateMockedClient(
                "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"content\":[{\"type\":\"text\",\"text\":\"plain text response\"}]}}");
            dict["plain-guid"] = client;

            var result = await svc.McpLogin("plain-guid", "config", 0);

            result.Should().NotBeNull("non-JSON payload should skip validation, not throw");
            svc.Dispose();
        }

        #endregion

        #region ── P-SessionRecovery: IsSessionError + retry budget ──

        /// <summary>
        /// IsSessionError must detect all session-related error signatures seen
        /// in production. Case-insensitive matching for resilience.
        /// </summary>
        [Test]
        public void IsSessionError_DetectsVariousSessionErrors()
        {
            var method = typeof(OrchestratorMcpService).GetMethod(
                "IsSessionError", BindingFlags.NonPublic | BindingFlags.Static);

            // "Session does not exist" — the exact error from runGuid=1b3be637
            IsSessionErrorResult(method, new InvalidOperationException(
                "MCP tool call error: [-32600] Session does not exist")).Should().BeTrue();

            // "session expired" — lowercase
            IsSessionErrorResult(method, new InvalidOperationException(
                "session expired")).Should().BeTrue();

            // "initialize" handshake failure
            IsSessionErrorResult(method, new InvalidOperationException(
                "initialize handshake rejected")).Should().BeTrue();

            // "does not exist" without "session" keyword
            IsSessionErrorResult(method, new InvalidOperationException(
                "Resource does not exist")).Should().BeTrue();

            // Non-session error — should NOT match
            IsSessionErrorResult(method, new InvalidOperationException(
                "HTTP 500 internal server error")).Should().BeFalse();

            // Network error — should NOT match
            IsSessionErrorResult(method, new InvalidOperationException(
                "Connection refused")).Should().BeFalse();
        }

        private static bool IsSessionErrorResult(System.Reflection.MethodInfo method,
            InvalidOperationException ex)
        {
            return (bool)method.Invoke(null, new object[] { ex });
        }

        /// <summary>
        /// CallMcpToolWithRetry must recover from a session error WITHOUT consuming
        /// the retry budget. After ResetSession + re-initialize, the next CallToolAsync
        /// should succeed.
        ///
        /// Sequence of HTTP calls:
        ///   1. initialize (1st CallToolAsync)
        ///   2. notification
        ///   3. tools/call → SESSION ERROR (throws InvalidOperationException)
        ///   4. initialize (re-init after ResetSession)
        ///   5. notification
        ///   6. tools/call → SUCCESS
        ///
        /// If session recovery consumed an attempt, the loop would exit early
        /// (MCP_MAX_RETRIES=3, but the real test is that attempt stays 0 after
        /// recovery and the call succeeds on the 2nd try).
        /// </summary>
        [Test]
        public async Task CallMcpToolWithRetry_SessionErrorDoesNotConsumeRetryBudget()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);
            var dict = GetPerCaseClientsDict(svc);

            var initResponse = "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"protocolVersion\":\"2025-03-26\",\"capabilities\":{}}}";
            var sessionError = "{\"jsonrpc\":\"2.0\",\"id\":1,\"error\":{\"code\":-32600,\"message\":\"Session does not exist\"}}";
            var successResponse = "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"content\":[{\"type\":\"text\",\"text\":\"{\\\"status\\\":\\\"success\\\"}\"}]}}";

            var handlerMock = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            handlerMock.Protected()
                .SetupSequence<Task<HttpResponseMessage>>(
                    "SendAsync", ItExpr.IsAny<HttpRequestMessage>(), ItExpr.IsAny<CancellationToken>())
                .ReturnsAsync(MakeOkResponse(initResponse))   // 1. initialize
                .ReturnsAsync(MakeOkResponse(initResponse))   // 2. notification (ignored)
                .ReturnsAsync(MakeOkResponse(sessionError))    // 3. tools/call → session error
                .ReturnsAsync(MakeOkResponse(initResponse))   // 4. re-initialize
                .ReturnsAsync(MakeOkResponse(initResponse))   // 5. notification (ignored)
                .ReturnsAsync(MakeOkResponse(successResponse)); // 6. tools/call → success

            var client = new McpProtocolClient(McpEndpoint, "playwright_mcp", 1);
            InjectMockHttpClient(client, handlerMock.Object);
            dict["session-guid"] = client;

            // McpLogin should recover from the session error and succeed
            var result = await svc.McpLogin("session-guid", "config", 0);

            result.Should().NotBeNull(
                "session recovery should allow the call to succeed after ResetSession");

            // Verify _initializeCount == 2 (two initialize cycles: 1st failed, 2nd succeeded)
            var initCountField = typeof(McpProtocolClient).GetField(
                "_initializeCount", BindingFlags.NonPublic | BindingFlags.Instance);
            var initCount = (int)initCountField.GetValue(client);
            initCount.Should().Be(2,
                "ResetSession should trigger a re-initialize on the next CallToolAsync");

            svc.Dispose();
        }

        /// <summary>
        /// CallMcpToolWithRetry must give up after MAX_SESSION_RECOVERIES (2)
        /// session errors, falling back to normal retry logic.
        ///
        /// With 3 consecutive session errors (exceeding MAX_SESSION_RECOVERIES=2),
        /// the 3rd session error is NOT caught by the session-recovery guard
        /// (sessionRecoveries >= MAX_SESSION_RECOVERIES), so it propagates as a
        /// normal failure.
        /// </summary>
        [Test]
        public void CallMcpToolWithRetry_ExceedsMaxSessionRecoveries_ThrowsAfter2Recoveries()
        {
            var svc = new OrchestratorMcpService(McpEndpoint);
            var dict = GetPerCaseClientsDict(svc);

            var initResponse = "{\"jsonrpc\":\"2.0\",\"id\":1,\"result\":{\"protocolVersion\":\"2025-03-26\",\"capabilities\":{}}}";
            var sessionError = "{\"jsonrpc\":\"2.0\",\"id\":1,\"error\":{\"code\":-32600,\"message\":\"Session does not exist\"}}";

            var handlerMock = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            var seq = handlerMock.Protected()
                .SetupSequence<Task<HttpResponseMessage>>(
                    "SendAsync", ItExpr.IsAny<HttpRequestMessage>(), ItExpr.IsAny<CancellationToken>());

            // 3 full cycles of (initialize + notification + tools/call-error)
            for (int i = 0; i < 3; i++)
            {
                seq.ReturnsAsync(MakeOkResponse(initResponse))   // initialize
                    .ReturnsAsync(MakeOkResponse(initResponse))  // notification
                    .ReturnsAsync(MakeOkResponse(sessionError)); // tools/call → error
            }

            var client = new McpProtocolClient(McpEndpoint, "playwright_mcp", 1);
            InjectMockHttpClient(client, handlerMock.Object);
            dict["exhaust-guid"] = client;

            // After 2 session recoveries, the 3rd error exceeds the budget and
            // falls through to normal retry, which eventually throws.
            Func<Task> act = async () => await svc.McpLogin("exhaust-guid", "config", 0);

            act.Should().ThrowAsync<InvalidOperationException>();

            svc.Dispose();
        }

        #endregion

        #region ── Helper: access private _perCasePlaywrightClients via reflection ──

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

        #endregion
    }
}
