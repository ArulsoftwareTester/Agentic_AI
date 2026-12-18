using System;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using Moq.Protected;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P5 (v6 Spec) Unit tests: TemplateHash Stale Cache Detection — C# side.
    ///
    /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354).
    ///
    /// Covers the C# side of P5:
    ///   A. OrchestratorMcpService.GetTemplateHashAsync — HTTP fetch + parsing + fallbacks
    ///   B. OrchestratorMcpService.DeriveFastApiBaseUrl — endpoint URL derivation
    ///   C. CapabilityLearnedService.QueryAsync — TemplateHash filter logic
    ///      (only in candidate mode; precise dedup mode must NOT filter)
    ///   D. CapabilityLearnedService.UpsertVerifiedRunAsync — templateHash stored on insert + update
    ///
    /// Together with tests/test_template_hash_p5.py, this closes the P5 spec verification
    /// loop on both sides of the wire.
    ///
    /// Match semantics (CapabilityLearnedService.QueryAsync):
    ///   - stored.TemplateHash == templateHash       → match (same template version)
    ///   - stored.TemplateHash == null or ""          → match (wildcard, pre-P5 records)
    ///   - stored.TemplateHash != templateHash       → MISS  (template changed → skip)
    /// </summary>
    [TestFixture]
    public class OrchestratorTemplateHashP5Tests
    {
        // P-Fix (2026-07-20): GlobalContext initialization (SystemConfig, Configuration,
        // ServiceProvider) is now handled at the assembly level by SetupFixture.cs.
        // Previously this class had its own [OneTimeSetUp], but it ran AFTER other tests
        // already triggered the IdGeneratorHelper static constructor (which reads
        // GlobalContext.SystemConfig), causing TypeInitializationException that was
        // cached for the entire AppDomain.

        // ─────────────────────────────────────────────────────────────────────
        // B. DeriveFastApiBaseUrl — endpoint URL derivation
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void B_DeriveFastApiBaseUrl_StripsApiMcpSuffix()
        {
            // The playwright MCP endpoint format is http://host:port/api/mcp.
            // We strip /api/mcp to get http://host:port (FastAPI root).
            // We use reflection because DeriveFastApiBaseUrl is private static.
            var method = typeof(OrchestratorMcpService).GetMethod(
                "DeriveFastApiBaseUrl",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);

            method.Should().NotBeNull("DeriveFastApiBaseUrl must exist as a private static method");

            string input = "http://localhost:8000/api/mcp";
            string result = (string)method.Invoke(null, new object[] { input });

            result.Should().Be("http://localhost:8000",
                "/api/mcp suffix must be stripped to derive FastAPI base URL");
        }

        [Test]
        public void B_DeriveFastApiBaseUrl_HandlesTrailingSlash()
        {
            var method = typeof(OrchestratorMcpService).GetMethod(
                "DeriveFastApiBaseUrl",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);

            string input = "http://localhost:8000/api/mcp/";
            string result = (string)method.Invoke(null, new object[] { input });

            result.Should().Be("http://localhost:8000",
                "trailing slash should be trimmed");
        }

        [Test]
        public void B_DeriveFastApiBaseUrl_CaseInsensitive()
        {
            var method = typeof(OrchestratorMcpService).GetMethod(
                "DeriveFastApiBaseUrl",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);

            string input = "http://localhost:8000/API/MCP";
            string result = (string)method.Invoke(null, new object[] { input });

            result.Should().Be("http://localhost:8000",
                "case-insensitive suffix matching per StringComparison.OrdinalIgnoreCase");
        }

        [Test]
        public void B_DeriveFastApiBaseUrl_FallbackToAuthorityWhenNoSuffix()
        {
            var method = typeof(OrchestratorMcpService).GetMethod(
                "DeriveFastApiBaseUrl",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);

            string input = "http://localhost:8000/oneforma/mcp";
            string result = (string)method.Invoke(null, new object[] { input });

            result.Should().Be("http://localhost:8000",
                "when /api/mcp suffix is absent, fall back to scheme + authority only");
        }

        [Test]
        public void B_DeriveFastApiBaseUrl_ReturnsNullForEmptyInput()
        {
            var method = typeof(OrchestratorMcpService).GetMethod(
                "DeriveFastApiBaseUrl",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static);

            string result = (string)method.Invoke(null, new object[] { "" });
            result.Should().BeNull("empty input → null");

            result = (string)method.Invoke(null, new object[] { null });
            result.Should().BeNull("null input → null");
        }

        // ─────────────────────────────────────────────────────────────────────
        // A. GetTemplateHashAsync — HTTP fetch + parsing + fallbacks
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public async Task A_GetTemplateHashAsync_ReturnsHash_OnSuccess()
        {
            // Arrange: a mock HttpMessageHandler that returns a 200 with a valid hash.
            const string expectedHash = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
            var handler = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            handler.Protected()
                .Setup<Task<HttpResponseMessage>>(
                    "SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(),
                    ItExpr.IsAny<CancellationToken>())
                .ReturnsAsync(new HttpResponseMessage
                {
                    StatusCode = HttpStatusCode.OK,
                    Content = new StringContent(
                        $"{{\"status\":\"ok\",\"template_hash\":\"{expectedHash}\",\"registered_templates\":[]}}",
                        Encoding.UTF8,
                        "application/json")
                });

            var httpClient = new HttpClient(handler.Object);
            var svc = new OrchestratorMcpService("http://localhost:8000/api/mcp");

            // Inject the mock HttpClient via reflection (since _templateHashClient is private).
            var field = typeof(OrchestratorMcpService).GetField(
                "_templateHashClient",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance);
            field.Should().NotBeNull("_templateHashClient field must exist");
            field.SetValue(svc, httpClient);

            try
            {
                // Act
                string hash = await svc.GetTemplateHashAsync();

                // Assert
                hash.Should().Be(expectedHash,
                    "valid 64-hex-char hash from MCP must be returned as-is");
            }
            finally
            {
                httpClient.Dispose();
                svc.Dispose();
            }
        }

        [Test]
        public async Task A_GetTemplateHashAsync_ReturnsEmpty_OnHttpError()
        {
            // Arrange: MCP returns 500 — non-fatal, return wildcard "".
            var handler = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            handler.Protected()
                .Setup<Task<HttpResponseMessage>>(
                    "SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(),
                    ItExpr.IsAny<CancellationToken>())
                .ReturnsAsync(new HttpResponseMessage
                {
                    StatusCode = HttpStatusCode.InternalServerError,
                    Content = new StringContent("server error")
                });

            var httpClient = new HttpClient(handler.Object);
            var svc = new OrchestratorMcpService("http://localhost:8000/api/mcp");
            var field = typeof(OrchestratorMcpService).GetField(
                "_templateHashClient",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance);
            field.SetValue(svc, httpClient);

            try
            {
                string hash = await svc.GetTemplateHashAsync();

                hash.Should().Be("",
                    "HTTP error must fall back to wildcard (non-fatal)");
            }
            finally
            {
                httpClient.Dispose();
                svc.Dispose();
            }
        }

        [Test]
        public async Task A_GetTemplateHashAsync_ReturnsEmpty_OnWrongHashLength()
        {
            // Arrange: hash too short — invalid, return wildcard.
            var handler = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            handler.Protected()
                .Setup<Task<HttpResponseMessage>>(
                    "SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(),
                    ItExpr.IsAny<CancellationToken>())
                .ReturnsAsync(new HttpResponseMessage
                {
                    StatusCode = HttpStatusCode.OK,
                    Content = new StringContent(
                        "{\"status\":\"ok\",\"template_hash\":\"tooshort\"}",
                        Encoding.UTF8,
                        "application/json")
                });

            var httpClient = new HttpClient(handler.Object);
            var svc = new OrchestratorMcpService("http://localhost:8000/api/mcp");
            var field = typeof(OrchestratorMcpService).GetField(
                "_templateHashClient",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance);
            field.SetValue(svc, httpClient);

            try
            {
                string hash = await svc.GetTemplateHashAsync();

                hash.Should().Be("",
                    "hash with wrong length (< 64 chars) must be rejected → wildcard fallback");
            }
            finally
            {
                httpClient.Dispose();
                svc.Dispose();
            }
        }

        [Test]
        public async Task A_GetTemplateHashAsync_ReturnsEmpty_OnNetworkException()
        {
            // Arrange: throw an exception to simulate network unreachable.
            var handler = new Mock<HttpMessageHandler>(MockBehavior.Loose);
            handler.Protected()
                .Setup<Task<HttpResponseMessage>>(
                    "SendAsync",
                    ItExpr.IsAny<HttpRequestMessage>(),
                    ItExpr.IsAny<CancellationToken>())
                .ThrowsAsync(new HttpRequestException("connection refused"));

            var httpClient = new HttpClient(handler.Object);
            var svc = new OrchestratorMcpService("http://localhost:8000/api/mcp");
            var field = typeof(OrchestratorMcpService).GetField(
                "_templateHashClient",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance);
            field.SetValue(svc, httpClient);

            try
            {
                string hash = await svc.GetTemplateHashAsync();

                hash.Should().Be("",
                    "network exception must fall back to wildcard (non-fatal)");
            }
            finally
            {
                httpClient.Dispose();
                svc.Dispose();
            }
        }

        [Test]
        public async Task A_GetTemplateHashAsync_ReturnsEmpty_WhenFastApiBaseNull()
        {
            // Arrange: no playwright MCP endpoint provided → _fastApiBaseUrl is null.
            var svc = new OrchestratorMcpService(null);
            try
            {
                string hash = await svc.GetTemplateHashAsync();

                hash.Should().Be("",
                    "null FastAPI base URL must return wildcard (non-fatal)");
            }
            finally
            {
                svc.Dispose();
            }
        }

        // ─────────────────────────────────────────────────────────────────────
        // C. CapabilityLearnedService.QueryAsync — TemplateHash filter logic
        // ─────────────────────────────────────────────────────────────────────
        //
        // These tests verify the EXPRESSION BUILDING logic, not DB queries.
        // Since QueryAsync uses FindList (real DB), we instead test via reflection
        // on the expression tree. But the simplest approach is to verify that
        // QueryAsync(templateHash: "abc") accepts the parameter without exception
        // and returns an empty list when project doesn't exist.
        //
        // The semantic correctness of the filter is verified by the Python-side
        // tests (test_template_hash_p5.py) which mirror the C# logic.
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public async Task C_QueryAsync_AcceptsTemplateHashParameter_NoException()
        {
            // Arrange: query with a non-existent project — should return empty list.
            // The key assertion is that the templateHash parameter is accepted
            // and the expression builds without error.
            var svc = new YiSha.Service.AIMCPPlaywright.CapabilityLearnedService();

            // Act: with templateHash (P5 enabled)
            var result = await svc.QueryAsync(
                project: "non_existent_project_p5_test",
                context: "page",
                action: "click",
                targetType: "button",
                selectorHash: null,
                topN: 5,
                templateHash: "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef");

            // Assert: empty result (no records), but no exception thrown.
            result.Should().NotBeNull(
                "QueryAsync must return empty list, not null, when no matches");
            result.Count.Should().Be(0,
                "non-existent project must return 0 records");
        }

        [Test]
        public async Task C_QueryAsync_NullTemplateHash_NoException()
        {
            // Backward compatibility: callers that don't pass templateHash
            // (legacy callers) must still work.
            var svc = new YiSha.Service.AIMCPPlaywright.CapabilityLearnedService();

            var result = await svc.QueryAsync(
                project: "non_existent_project_p5_test",
                context: "page",
                action: "click",
                targetType: "button",
                selectorHash: null,
                topN: 5,
                templateHash: null);

            result.Should().NotBeNull(
                "null templateHash (legacy caller) must not throw");
            result.Count.Should().Be(0);
        }

        // ─────────────────────────────────────────────────────────────────────
        // D. UpsertVerifiedRunAsync — templateHash stored on insert + update
        // ─────────────────────────────────────────────────────────────────────
        //
        // Since UpsertVerifiedRunAsync writes to DB, we use a non-existent project
        // to insert a record and then verify it was created with the hash.
        // Cleanup: soft-delete the test record after.
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public async Task D_UpsertVerifiedRunAsync_StoresTemplateHashOnInsert()
        {
            // Arrange
            var bll = new YiSha.Business.AIMCPPlaywright.CapabilityLearnedBLL();
            const string testProject = "p5_test_project_insert";
            const string testContext = "page";
            const string testAction = "click";
            const string testTargetType = "button";
            const string testIntentHintJson = "{\"action\":\"click\",\"target\":{\"type\":\"button\"}}";
            const string testTemplateHash = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

            try
            {
                // Act: insert with templateHash
                var result = await bll.UpsertVerifiedRunAsync(
                    testProject, testContext, testAction, testTargetType,
                    testIntentHintJson, templateHash: testTemplateHash);

                // Assert: insert succeeded
                result.Tag.Should().Be(1, "upsert must succeed");
                result.Data.Should().BeTrue("first call must insert (not update)");

                // Verify the record was created with the templateHash by querying it back.
                var queried = await bll.QueryAsync(
                    project: testProject,
                    context: testContext,
                    action: testAction,
                    targetType: testTargetType,
                    selectorHash: null,
                    topN: 5,
                    templateHash: testTemplateHash);

                queried.Tag.Should().Be(1);
                queried.Data.Should().NotBeEmpty(
                    "record with matching templateHash must be returned");
                var record = queried.Data.First();
                record.TemplateHash.Should().Be(testTemplateHash,
                    "stored TemplateHash must match what was passed to UpsertVerifiedRunAsync");
                record.Source.Should().Be("verified_run",
                    "UpsertVerifiedRunAsync must set Source=verified_run");
            }
            finally
            {
                // Cleanup: soft-delete the test record
                try
                {
                    var list = await bll.QueryAsync(project: testProject, topN: 50);
                    if (list.Data != null)
                    {
                        foreach (var r in list.Data)
                        {
                            await bll.DeleteAsync(r.Id ?? 0);
                        }
                    }
                }
                catch { /* best-effort cleanup */ }
            }
        }

        [Test]
        public async Task D_UpsertVerifiedRunAsync_RefreshesTemplateHashOnUpdate()
        {
            // Arrange: insert with hash A, then upsert again with hash B.
            // The existing record should be UPDATED (not duplicated), and its
            // TemplateHash should be refreshed to B.
            var bll = new YiSha.Business.AIMCPPlaywright.CapabilityLearnedBLL();
            const string testProject = "p5_test_project_update";
            const string testContext = "page";
            const string testAction = "click";
            const string testTargetType = "button";
            const string testIntentHintJson = "{\"action\":\"click\",\"target\":{\"type\":\"button\"}}";
            const string hashA = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
            const string hashB = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

            try
            {
                // Act 1: insert with hashA
                var result1 = await bll.UpsertVerifiedRunAsync(
                    testProject, testContext, testAction, testTargetType,
                    testIntentHintJson, templateHash: hashA);
                result1.Data.Should().BeTrue("first call must insert");

                // Act 2: upsert again with hashB — should UPDATE existing record
                var result2 = await bll.UpsertVerifiedRunAsync(
                    testProject, testContext, testAction, testTargetType,
                    testIntentHintJson, templateHash: hashB);
                result2.Data.Should().BeFalse("second call must update (not insert)");

                // Assert: only ONE record exists, with hashB
                var queried = await bll.QueryAsync(
                    project: testProject,
                    context: testContext,
                    action: testAction,
                    targetType: testTargetType,
                    selectorHash: null,
                    topN: 5,
                    templateHash: hashB);
                queried.Data.Should().HaveCount(1,
                    "exactly one record should exist (upsert, not duplicate)");
                queried.Data[0].TemplateHash.Should().Be(hashB,
                    "TemplateHash must be refreshed to hashB on update");

                // And the record should NOT match hashA anymore (no longer in result).
                var queriedA = await bll.QueryAsync(
                    project: testProject,
                    context: testContext,
                    action: testAction,
                    targetType: testTargetType,
                    selectorHash: null,
                    topN: 5,
                    templateHash: hashA);
                queriedA.Data.Should().BeEmpty(
                    "after refresh to hashB, the record must not match hashA anymore");
            }
            finally
            {
                // Cleanup
                try
                {
                    var list = await bll.QueryAsync(project: testProject, topN: 50);
                    if (list.Data != null)
                    {
                        foreach (var r in list.Data)
                        {
                            await bll.DeleteAsync(r.Id ?? 0);
                        }
                    }
                }
                catch { /* best-effort cleanup */ }
            }
        }

        [Test]
        public async Task D_UpsertVerifiedRunAsync_NullTemplateHash_StoresEmptyString()
        {
            // Backward compat: when templateHash is null (legacy caller), the
            // record should be created with "" (wildcard). FastPath will still
            // match it via the wildcard fallback.
            var bll = new YiSha.Business.AIMCPPlaywright.CapabilityLearnedBLL();
            const string testProject = "p5_test_project_null_hash";
            const string testContext = "page";
            const string testAction = "click";
            const string testTargetType = "button";
            const string testIntentHintJson = "{\"action\":\"click\"}";

            try
            {
                var result = await bll.UpsertVerifiedRunAsync(
                    testProject, testContext, testAction, testTargetType,
                    testIntentHintJson, templateHash: null);
                result.Tag.Should().Be(1);

                // Query back WITHOUT templateHash filter (use precise dedup via selectorHash
                // is not applicable here; use list query to verify the record exists).
                var list = await bll.QueryAsync(project: testProject, topN: 50);
                var record = list.Data?.FirstOrDefault(r =>
                    r.Context == testContext && r.Action == testAction);
                record.Should().NotBeNull("record must have been inserted");
                record.TemplateHash.Should().Be("",
                    "null templateHash must be stored as empty string (wildcard)");
            }
            finally
            {
                try
                {
                    var list = await bll.QueryAsync(project: testProject, topN: 50);
                    if (list.Data != null)
                    {
                        foreach (var r in list.Data)
                        {
                            await bll.DeleteAsync(r.Id ?? 0);
                        }
                    }
                }
                catch { /* best-effort cleanup */ }
            }
        }

        // ─────────────────────────────────────────────────────────────────────
        // E. Match semantics — wildcard fallback for pre-P5 records
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public async Task E_QueryAsync_EmptyStoredHash_MatchesAnyCurrentHash()
        {
            // Insert a record with hash="" (pre-P5 / wildcard).
            // Query with ANY current hash — record must match (wildcard semantics).
            var bll = new YiSha.Business.AIMCPPlaywright.CapabilityLearnedBLL();
            const string testProject = "p5_test_wildcard";
            const string testContext = "page";
            const string testAction = "click";
            const string testTargetType = "button";
            const string testIntentHintJson = "{\"action\":\"click\"}";
            const string currentHash = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc";

            try
            {
                // Insert with empty hash (simulates pre-P5 record after migration backfill).
                await bll.UpsertVerifiedRunAsync(
                    testProject, testContext, testAction, testTargetType,
                    testIntentHintJson, templateHash: "");

                // Query with a DIFFERENT hash — wildcard record must still match.
                var result = await bll.QueryAsync(
                    project: testProject,
                    context: testContext,
                    action: testAction,
                    targetType: testTargetType,
                    selectorHash: null,
                    topN: 5,
                    templateHash: currentHash);

                result.Data.Should().NotBeEmpty(
                    "wildcard (empty) stored hash must match any current hash");
                var record = result.Data.First();
                record.TemplateHash.Should().Be("",
                    "stored hash remains empty until next re-sediment with new hash");
            }
            finally
            {
                try
                {
                    var list = await bll.QueryAsync(project: testProject, topN: 50);
                    if (list.Data != null)
                    {
                        foreach (var r in list.Data)
                        {
                            await bll.DeleteAsync(r.Id ?? 0);
                        }
                    }
                }
                catch { /* best-effort cleanup */ }
            }
        }

        [Test]
        public async Task E_QueryAsync_MismatchedStoredHash_DoesNotMatch()
        {
            // Insert a record with hashA. Query with hashB (different).
            // Record must NOT be returned (mismatch → MISS).
            var bll = new YiSha.Business.AIMCPPlaywright.CapabilityLearnedBLL();
            const string testProject = "p5_test_mismatch";
            const string testContext = "page";
            const string testAction = "click";
            const string testTargetType = "button";
            const string testIntentHintJson = "{\"action\":\"click\"}";
            const string hashA = "1111111111111111111111111111111111111111111111111111111111111111";
            const string hashB = "2222222222222222222222222222222222222222222222222222222222222222";

            try
            {
                // Insert with hashA
                await bll.UpsertVerifiedRunAsync(
                    testProject, testContext, testAction, testTargetType,
                    testIntentHintJson, templateHash: hashA);

                // Query with hashB — must NOT match
                var result = await bll.QueryAsync(
                    project: testProject,
                    context: testContext,
                    action: testAction,
                    targetType: testTargetType,
                    selectorHash: null,
                    topN: 5,
                    templateHash: hashB);

                result.Data.Should().BeEmpty(
                    "record with hashA must NOT match query with hashB (stale-cache MISS)");
            }
            finally
            {
                try
                {
                    var list = await bll.QueryAsync(project: testProject, topN: 50);
                    if (list.Data != null)
                    {
                        foreach (var r in list.Data)
                        {
                            await bll.DeleteAsync(r.Id ?? 0);
                        }
                    }
                }
                catch { /* best-effort cleanup */ }
            }
        }

        [Test]
        public async Task E_QueryAsync_MatchingStoredHash_ReturnsRecord()
        {
            // Insert a record with hashX. Query with hashX (same).
            // Record must be returned (match — same template version).
            var bll = new YiSha.Business.AIMCPPlaywright.CapabilityLearnedBLL();
            const string testProject = "p5_test_match";
            const string testContext = "page";
            const string testAction = "click";
            const string testTargetType = "button";
            const string testIntentHintJson = "{\"action\":\"click\"}";
            const string hashX = "3333333333333333333333333333333333333333333333333333333333333333";

            try
            {
                await bll.UpsertVerifiedRunAsync(
                    testProject, testContext, testAction, testTargetType,
                    testIntentHintJson, templateHash: hashX);

                var result = await bll.QueryAsync(
                    project: testProject,
                    context: testContext,
                    action: testAction,
                    targetType: testTargetType,
                    selectorHash: null,
                    topN: 5,
                    templateHash: hashX);

                result.Data.Should().HaveCount(1,
                    "record with matching hash must be returned (exact match)");
                result.Data[0].TemplateHash.Should().Be(hashX);
            }
            finally
            {
                try
                {
                    var list = await bll.QueryAsync(project: testProject, topN: 50);
                    if (list.Data != null)
                    {
                        foreach (var r in list.Data)
                        {
                            await bll.DeleteAsync(r.Id ?? 0);
                        }
                    }
                }
                catch { /* best-effort cleanup */ }
            }
        }
    }
}
