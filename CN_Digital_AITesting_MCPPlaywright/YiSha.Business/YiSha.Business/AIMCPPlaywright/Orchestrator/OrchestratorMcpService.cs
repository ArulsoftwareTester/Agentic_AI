using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// MCP 服务层 - 统一封装对双 MCP Server 的调用 (仅 MCP 协议)
    ///
    /// 双 MCP Server 架构:
    ///   ┌─────────────────────────────────────────────────────────────┐
    ///   │  playwright_mcp (基础设施层)                                │
    ///   │  端点: {BaseUrl}/api/mcp                                   │
    ///   │  职责: 浏览器生命周期管理 + 脚本执行                         │
    ///   │  工具: execute_script, close_browser, login,                │
    ///   │        open_homepage, capture_page, data_cleaning, ping     │
    ///   │                                                           │
    ///   │  oneforma_mcp (业务操作层)                                 │
    ///   │  端点: {OneFormaMcpEndpoint}                               │
    ///   │  职责: UI 交互代码生成 (确定性代码，不需要 LLM)             │
    ///   │  工具: fill_input_by_label_or_placeholder,                  │
    ///   │        select_option_from_dropdown_or_radio,                │
    ///   │        click_button_or_text_or_breadcrumb,                  │
    ///   │        navigate_hierarchical_menu, verify_*, upload_file    │
    ///   └─────────────────────────────────────────────────────────────┘
    ///
    /// Phase3 执行策略:
    ///   1. 优先调 oneforma_mcp 业务工具 → 生成确定性 Playwright 代码 (<1s)
    ///   2. 降级: 工具不支持的步骤 → LLM 生成脚本 (5-15s)
    ///   3. 两种代码最终都通过 playwright_mcp.execute_script 执行
    /// </summary>
    public class OrchestratorMcpService : IDisposable, IToolDefinitionProvider
    {
        /* MCP 协议客户端 - 用于调用 MCP 工具 (JSON-RPC 2.0 over HTTP) */

        /* P-PerCaseClient: playwright_mcp client is now per-case (keyed by runGuid)
         * to isolate _sessionId across concurrent batch-run cases.
         *
         * Root cause (runGuid=1b3be637 batch run 2026-08-08): OrchestratorMcpService
         * is a singleton held by CaseExecutionOrchestrator. All concurrent cases shared
         * ONE McpProtocolClient instance, whose mutable _sessionId field raced:
         *   - Case A init → _sessionId = "A"
         *   - Case B init → _sessionId = "B" (overwrites A)
         *   - Case A's next call sends header "B" → MCP can't find session → empty response
         *   - CallToolAsync doesn't throw on empty response (no "error" key) → false success
         *   - Phase2 writes "Browser opened" but MCP log has no record → Step1 "Session does not exist"
         *
         * Fix: each case gets its own McpProtocolClient via GetOrCreatePlaywrightClient(runGuid).
         * The client is disposed when the case ends (ReleaseCaseClient in finally block). */
        private readonly string _playwrightMcpEndpoint;
        private readonly ConcurrentDictionary<string, McpProtocolClient> _perCasePlaywrightClients;

        private readonly McpProtocolClient _oneformaMcpClient;
        private readonly AsyncLocal<MobileStepScope> _mobileStep = new AsyncLocal<MobileStepScope>();

        internal IDisposable BeginMobileStep(DateTimeOffset deadlineUtc, CancellationToken cancellationToken)
        {
            var scope = new MobileStepScope(this, deadlineUtc, cancellationToken, _mobileStep.Value);
            _mobileStep.Value = scope;
            return scope;
        }

        private sealed class MobileStepScope : IDisposable
        {
            private readonly OrchestratorMcpService _owner;
            private readonly MobileStepScope _previous;
            internal DateTimeOffset DeadlineUtc { get; }
            internal CancellationToken CancellationToken { get; }

            internal MobileStepScope(OrchestratorMcpService owner, DateTimeOffset deadlineUtc,
                CancellationToken cancellationToken, MobileStepScope previous)
            {
                _owner = owner;
                _previous = previous;
                DeadlineUtc = deadlineUtc;
                CancellationToken = cancellationToken;
            }

            public void Dispose() => _owner._mobileStep.Value = _previous;
        }

        /* Task 2 (batch-run-first-step-latency spec): MCP transport batch-internal reuse.
         *
         * When a batch run is active (SetBatchSharedContext was called with a batchRunId),
         * GetOrCreatePlaywrightClient returns a single shared McpProtocolClient instead
         * of creating one per case. Batch run cases execute serially, so the shared
         * client doesn't need concurrency protection. The shared client is disposed by
         * ClearBatchSharedContext (called in the batch run's finally block), NOT by
         * ReleaseCaseClient (which becomes a no-op in batch mode).
         *
         * Combined with McpProtocolClient.CallToolAsync only re-initializing when the
         * session is missing or the last call failed, this saves the ~4.1s JSON-RPC
         * handshake cost on every CallToolAsync after the first one in the batch.
         *
         * When _batchRunId is null/empty, the per-case client path is used unchanged
         * (concurrent / non-batch scenarios still need per-case isolation). */
        private McpProtocolClient _batchSharedClient;
        private string _batchRunId;

        /* P5 (v6 Spec): FastAPI base URL (e.g. http://localhost:8000), derived
         * from playwrightMcpEndpoint by stripping the /api/mcp suffix. Used by
         * GetTemplateHashAsync() to call /api/template_hash.
         * Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354) */
        private readonly string _fastApiBaseUrl;
        private HttpClient _templateHashClient;

        public OrchestratorMcpService(
            string playwrightMcpEndpoint,
            string oneformaMcpEndpoint = null)
        {
            /* P-PerCaseClient: store endpoint URL for lazy per-case client creation.
             * Clients are created on first use (GetOrCreatePlaywrightClient) and
             * disposed when the case ends (ReleaseCaseClient). */
            _playwrightMcpEndpoint = playwrightMcpEndpoint;
            _perCasePlaywrightClients = new ConcurrentDictionary<string, McpProtocolClient>();

            if (!string.IsNullOrEmpty(playwrightMcpEndpoint))
            {
                /* P5: derive FastAPI base URL from playwright MCP endpoint.
                 * playwrightMcpEndpoint format: http://host:port/api/mcp
                 * We strip the trailing /api/mcp (case-insensitive) to get
                 * http://host:port — the FastAPI root that serves /api/template_hash. */
                _fastApiBaseUrl = DeriveFastApiBaseUrl(playwrightMcpEndpoint);
            }
            else
            {
                _fastApiBaseUrl = null;
            }

            if (!string.IsNullOrEmpty(oneformaMcpEndpoint))
            {
                _oneformaMcpClient = new McpProtocolClient(
                    oneformaMcpEndpoint, "oneforma_mcp",
                    OrchestratorConstants.MCP_TIMEOUT_MINUTES);
            }

            LogHelper.Info(
                $"[McpService] Initialized: playwright={playwrightMcpEndpoint ?? "(null)"}, " +
                $"oneforma={oneformaMcpEndpoint ?? "(null)"}, " +
                $"fastApiBase={_fastApiBaseUrl ?? "(null)"}");
        }

        /// <summary>
        /// Derive FastAPI base URL from playwright MCP endpoint.
        /// Example: "http://localhost:8000/api/mcp" → "http://localhost:8000"
        /// </summary>
        private static string DeriveFastApiBaseUrl(string playwrightMcpEndpoint)
        {
            if (string.IsNullOrEmpty(playwrightMcpEndpoint)) return null;
            try
            {
                /* Strip /api/mcp suffix (case-insensitive) if present. */
                int idx = playwrightMcpEndpoint.IndexOf("/api/mcp", StringComparison.OrdinalIgnoreCase);
                if (idx > 0)
                {
                    return playwrightMcpEndpoint.Substring(0, idx).TrimEnd('/');
                }
                /* Fallback: use Uri.GetLeftPart to get scheme + authority only. */
                var uri = new Uri(playwrightMcpEndpoint);
                return uri.GetLeftPart(UriPartial.Authority).TrimEnd('/');
            }
            catch
            {
                return null;
            }
        }

        public void Dispose()
        {
            /* P-PerCaseClient: dispose all per-case playwright clients */
            foreach (var kvp in _perCasePlaywrightClients)
            {
                try { kvp.Value?.Dispose(); }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[McpService] Failed to dispose playwright client for runGuid={kvp.Key}: {ex.Message}");
                }
            }
            _perCasePlaywrightClients.Clear();

            /* Task 2: dispose the batch-shared client if still alive (defensive —
             * ClearBatchSharedContext should already have done this at batch end). */
            try { _batchSharedClient?.Dispose(); }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[McpService] Failed to dispose batch-shared client: {ex.Message}");
            }
            _batchSharedClient = null;
            _batchRunId = null;

            _oneformaMcpClient?.Dispose();
            _templateHashClient?.Dispose();
        }

        #region ── Task 2 (batch-run-first-step-latency): batch-internal client reuse ──

        /// <summary>
        /// Task 2 (batch-run-first-step-latency spec): mark the start of a batch run
        /// so that subsequent GetOrCreatePlaywrightClient calls return a single shared
        /// McpProtocolClient instead of creating one per case.
        ///
        /// Batch run cases execute serially (one case completes before the next
        /// starts), so the shared client doesn't need concurrency protection.
        ///
        /// Called at batch run start (e.g. CaseExecutionOrchestrator.ExecuteCaseAsync
        /// entry). The shared client is lazy-created on the first
        /// GetOrCreatePlaywrightClient call during batch mode, and is disposed by
        /// ClearBatchSharedContext (called in the batch run's finally block).
        ///
        /// Passing null or an empty string clears the batch context (defensive —
        /// callers should use ClearBatchSharedContext explicitly).
        /// </summary>
        /// <param name="batchRunId">
        /// Batch run GUID (RunHistory.RunBatchGuid). When non-empty, subsequent
        /// GetOrCreatePlaywrightClient calls use the shared client. When null/empty,
        /// batch mode is disabled and the per-case client path is used.
        /// </param>
        public void SetBatchSharedContext(string batchRunId)
        {
            _batchRunId = batchRunId;
            LogHelper.Info(
                $"[McpService] SetBatchSharedContext: batchRunId={batchRunId ?? "(null)"} " +
                $"(subsequent GetOrCreatePlaywrightClient calls will use shared client)");
        }

        /// <summary>
        /// Task 2 (batch-run-first-step-latency spec): clear the batch shared context
        /// and dispose the shared McpProtocolClient.
        ///
        /// Called in the batch run's finally block (e.g.
        /// CaseExecutionOrchestrator.ExecuteCaseAsync finally) so the shared client
        /// is released promptly after the batch completes. Safe to call when batch
        /// mode was never set (no-op in that case).
        /// </summary>
        public void ClearBatchSharedContext()
        {
            if (_batchSharedClient != null)
            {
                try { _batchSharedClient?.Dispose(); }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[McpService] Failed to dispose batch-shared client: {ex.Message}");
                }
                LogHelper.Info(
                    $"[McpService] ClearBatchSharedContext: disposed shared client " +
                    $"(batchRunId={_batchRunId ?? "(null)"})");
            }
            else
            {
                LogHelper.Info(
                    $"[McpService] ClearBatchSharedContext: no shared client to dispose " +
                    $"(batchRunId={_batchRunId ?? "(null)"})");
            }
            _batchSharedClient = null;
            _batchRunId = null;
        }

        #endregion

        #region ── P-PerCaseClient: per-case McpProtocolClient management ──

        /// <summary>
        /// Get or create a per-case McpProtocolClient for the given runGuid.
        ///
        /// Each case gets its own client instance so that the mutable _sessionId
        /// field is isolated across concurrent batch-run cases. The client is
        /// created lazily on first use and disposed via ReleaseCaseClient when
        /// the case ends (ExecuteCaseAsync finally block).
        /// </summary>
        /// <param name="runGuid">Case run identifier (also used as browser_id)</param>
        /// <returns>McpProtocolClient for this case, or null if endpoint not configured</returns>
        private McpProtocolClient GetOrCreatePlaywrightClient(string runGuid)
        {
            if (string.IsNullOrEmpty(_playwrightMcpEndpoint))
            {
                return null;
            }

            /* Task 2 (batch-run-first-step-latency): when batch mode is active,
             * return the shared client (lazy-created on first call). All cases
             * in the batch reuse the same McpProtocolClient instance, so the
             * JSON-RPC handshake (InitializeAsync) cost is paid only once per
             * batch (subsequent CallToolAsync calls skip re-init when the session
             * is alive and the last call succeeded).
             *
             * When _batchRunId is null/empty, fall back to the per-case client
             * path (concurrent / non-batch scenarios still need per-case
             * isolation of the mutable _sessionId field). */
            if (!string.IsNullOrEmpty(_batchRunId))
            {
                if (_batchSharedClient == null)
                {
                    _batchSharedClient = new McpProtocolClient(
                        _playwrightMcpEndpoint, "playwright_mcp",
                        OrchestratorConstants.MCP_TIMEOUT_MINUTES);
                    LogHelper.Info(
                        $"[McpService] Created batch-shared playwright_mcp client " +
                        $"(batchRunId={_batchRunId}, runGuid={runGuid})");
                }
                else
                {
                    LogHelper.Info(
                        $"[McpService] Reusing batch-shared playwright_mcp client " +
                        $"(batchRunId={_batchRunId}, runGuid={runGuid})");
                }
                return _batchSharedClient;
            }

            return _perCasePlaywrightClients.GetOrAdd(runGuid, key =>
            {
                var client = new McpProtocolClient(
                    _playwrightMcpEndpoint, "playwright_mcp",
                    OrchestratorConstants.MCP_TIMEOUT_MINUTES);
                LogHelper.Info(
                    $"[McpService] Created per-case playwright_mcp client for runGuid={key} " +
                    $"(active clients: {_perCasePlaywrightClients.Count + 1})");
                return client;
            });
        }

        /// <summary>
        /// Release the per-case McpProtocolClient for the given runGuid.
        ///
        /// Called in ExecuteCaseAsync's finally block to dispose the client
        /// after the case completes (success, failure, or cancel). This ensures
        /// the HttpClient and session are cleaned up promptly, preventing
        /// resource leaks in long-running batch runs with many cases.
        /// </summary>
        /// <param name="runGuid">Case run identifier</param>
        public void ReleaseCaseClient(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return;
            }

            /* Task 2 (batch-run-first-step-latency): when batch mode is active,
             * the client returned by GetOrCreatePlaywrightClient was the shared
             * one — NOT stored in _perCasePlaywrightClients. Do NOT dispose it
             * here; it will be disposed by ClearBatchSharedContext at batch end.
             * Releasing the per-case dictionary would also be wrong, since the
             * shared client is never added to it. */
            if (!string.IsNullOrEmpty(_batchRunId))
            {
                LogHelper.Info(
                    $"[McpService] ReleaseCaseClient: batch mode active (batchRunId={_batchRunId}), " +
                    $"skipping per-case dispose for runGuid={runGuid} (shared client disposed at batch end)");
                return;
            }

            if (_perCasePlaywrightClients.TryRemove(runGuid, out var client))
            {
                try
                {
                    client?.Dispose();
                    LogHelper.Info(
                        $"[McpService] Released per-case playwright_mcp client for runGuid={runGuid} " +
                        $"(active clients: {_perCasePlaywrightClients.Count})");
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[McpService] Failed to dispose playwright client for runGuid={runGuid}: {ex.Message}");
                }
            }
        }

        /// <summary>
        /// Query whether the Python session_pool has an active session for the given runGuid.
        ///
        /// This is a read-only check — it does NOT modify session state. Used by
        /// OrchestratorStepExecutor before each step to detect a missing session
        /// (Spec: single-owner-session-lifecycle/spec.md Change 6). A missing session
        /// is a hard fail — the step is failed with RootCauseCode="SESSION_MISSING"
        /// rather than auto-rebuilt (the previous rebuild-via-login path was
        /// removed).
        ///
        /// Calls the MCP get_session_status tool exposed by Phase A. The tool returns
        /// {exists: bool, age_seconds: int, last_access: str, has_browser, has_context,
        /// has_page}. This method extracts the "exists" field and returns it as a bool.
        ///
        /// Never throws — on any exception (network error, parse failure, null client),
        /// returns false so the caller (OrchestratorStepExecutor) can fail the step.
        /// Throwing here would break step execution; returning false lets the gate
        /// handle the missing session gracefully.
        /// </summary>
        /// <param name="runGuid">Case run identifier (also used as browser_id)</param>
        /// <returns>true if session exists, false otherwise (never throws)</returns>
        public virtual async Task<bool> GetSessionStatusAsync(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return false;
            }

            var client = GetOrCreatePlaywrightClient(runGuid);
            if (client == null)
            {
                LogHelper.Warn(
                    $"[McpService] GetSessionStatus: no playwright client for runGuid={runGuid}");
                return false;
            }

            try
            {
                var response = await CallMcpToolWithRetry(client, "get_session_status",
                    new Dictionary<string, object>
                    {
                        ["browser_id"] = runGuid,
                        ["runGuid"] = runGuid
                    });

                var toolJson = ExtractContentJson(response);
                var existsToken = toolJson?["exists"];
                bool exists = existsToken != null && existsToken.Value<bool>();

                LogHelper.Info(
                    $"[McpService] GetSessionStatus: runGuid={runGuid}, exists={exists}");
                return exists;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[McpService] GetSessionStatus: runGuid={runGuid}, query failed " +
                    $"(non-fatal, treating as not-exist): {ex.Message}");
                return false;
            }
        }

        #endregion

        #region ── Phase2: 登录 ──

        /// <summary>
        /// 登录操作 - Phase2 使用
        ///
        /// 调 playwright_mcp 的 login 工具
        /// </summary>
        /// <param name="browserId">浏览器实例 ID (runGuid)</param>
        /// <param name="config">登录配置 (Base64 编码的用户凭据 JSON)</param>
        /// <param name="isMonitor">是否监控模式</param>
        /// <param name="debugMode">调试模式开关 (0=正常, 1=调试+视频录制)</param>
        public virtual async Task<JObject> McpLogin(
            string browserId, string config, int isMonitor, byte debugMode = 0)
        {
            var client = GetOrCreatePlaywrightClient(browserId);

            LogHelper.Info(
                $"[McpService] McpLogin: hasPlaywrightClient={client != null}, " +
                $"browserId={browserId}, debugMode={debugMode}");

            if (client == null)
            {
                throw new InvalidOperationException(
                    "playwright_mcp client not initialized, cannot login");
            }

            var response = await CallMcpToolWithRetry(client, "login",
                new Dictionary<string, object>
                {
                    ["browser_id"] = browserId,
                    ["config"] = config,
                    ["isMonitor"] = isMonitor,
                    ["runGuid"] = browserId,
                    ["debug_mode"] = (int)debugMode
                });

            /* P-LoginValidation: validate the login tool's actual payload, not just
             * the JSON-RPC envelope. Previously McpLogin returned whatever
             * CallMcpToolWithRetry returned, even if the login tool itself reported
             * status="error" inside its content payload. Phase2 then proceeded to
             * "Browser opened" without checking, causing Step1 to fail with
             * "Session does not exist".
             *
             * Evidence (runGuid=1b3be637 batch run 2026-08-08): McpLogin returned an
             * empty JObject (no "result"/"error" at JSON-RPC level), CallMcpToolWithRetry
             * did not throw, Phase2 wrote "Browser opened", but MCP log had no login
             * record → Step1 failed.
             *
             * Now: extract the tool JSON payload and check status. If status is
             * "error"/"failed", throw so Phase2 stops early instead of proceeding. */
            ValidateLoginResponse(response, browserId);

            return response;
        }

        /// <summary>
        /// Validate that the MCP login tool actually succeeded by inspecting its
        /// content payload (not just the JSON-RPC envelope).
        ///
        /// MCP response format:
        ///   { "result": { "content": [ { "type": "text", "text": "{status:success,...}" } ] } }
        ///
        /// This method parses the inner JSON and checks the "status" field. If the
        /// status is "error" or "failed", it throws InvalidOperationException so the
        /// orchestrator fails fast instead of proceeding to Phase3 with a dead session.
        /// </summary>
        /// <param name="response">Raw MCP JSON-RPC response from CallMcpToolWithRetry</param>
        /// <param name="browserId">Browser ID for log context</param>
        /// <exception cref="InvalidOperationException">Thrown when login tool reports failure</exception>
        private static void ValidateLoginResponse(JObject response, string browserId)
        {
            var toolJson = ExtractContentJson(response);
            if (toolJson == null)
            {
                /* Can't parse the payload — log a warning but don't throw, to avoid
                 * breaking backward compatibility with MCP servers that return
                 * non-JSON content. The downstream execute_script will surface the
                 * real failure if the session is truly dead. */
                LogHelper.Warn(
                    $"[McpService] McpLogin: could not parse tool payload from response " +
                    $"for browserId={browserId}, skipping status validation");
                return;
            }

            /* Log response summary (truncated to 200 chars) for diagnostics */
            var summary = toolJson.ToString(Formatting.None);
            if (summary.Length > 200) summary = summary.Substring(0, 200) + "...";
            LogHelper.Info(
                $"[McpService] McpLogin response for browserId={browserId}: {summary}");

            var status = toolJson["status"]?.Value<string>() ?? "";
            if (status.Equals("error", StringComparison.OrdinalIgnoreCase) ||
                status.Equals("failed", StringComparison.OrdinalIgnoreCase))
            {
                var error = toolJson["error"]?.Value<string>()
                    ?? toolJson["message"]?.Value<string>()
                    ?? "(no error detail in payload)";
                throw new InvalidOperationException(
                    $"MCP login tool reported failure (status={status}): {error}");
            }
        }

        /// <summary>
        /// Extract the inner JSON payload from an MCP JSON-RPC response.
        ///
        /// MCP wraps tool results as:
        ///   { "result": { "content": [ { "type": "text", "text": "<json>" } ] } }
        /// This method unwraps the text and parses it as a JObject.
        /// Returns null if the payload cannot be parsed as JSON.
        /// </summary>
        private static JObject ExtractContentJson(JObject response)
        {
            try
            {
                var result = response["result"];
                if (result == null) return null;

                var text = ExtractTextFromContent(result["content"]);
                if (string.IsNullOrEmpty(text)) return null;

                text = text.TrimStart();
                if (!text.StartsWith("{")) return null;

                return JObject.Parse(text);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[McpService] Failed to extract content JSON from MCP response: {ex.Message}");
                return null;
            }
        }

        #endregion

        #region ── Phase3: 步骤执行 ──

        /// <summary>
        /// 调用 oneforma_mcp 业务工具 - Phase3 优先路径
        ///
        /// oneforma_mcp 工具会生成确定性 Playwright 代码并上传到临时文件，
        /// 返回包含代码 URL 的结果。C# 侧下载代码后通过 execute_script 执行。
        /// </summary>
        public virtual async Task<McpToolResult> CallOneFormaToolAsync(
            string toolName, Dictionary<string, object> arguments)
        {
            LogHelper.Info(
                $"[McpService] CallOneFormaToolAsync: tool={toolName}, " +
                $"hasOneformaClient={_oneformaMcpClient != null}");

            if (_oneformaMcpClient == null)
            {
                LogHelper.Warn("[McpService] oneforma_mcp client is NULL, returning NotAvailable");
                return McpToolResult.NotAvailable(
                    "oneforma_mcp endpoint not configured");
            }

            try
            {
                JObject response;
                var mobileStep = _mobileStep.Value;
                if (mobileStep != null && toolName == "structured_intent_executor")
                {
                    mobileStep.CancellationToken.ThrowIfCancellationRequested();
                    var remaining = mobileStep.DeadlineUtc - DateTimeOffset.UtcNow;
                    if (remaining <= TimeSpan.Zero)
                        throw new OperationCanceledException("Mobile step deadline already expired");

                    // A request-owned client avoids changing shared HTTP timeouts or replaying device actions.
                    using var client = new McpProtocolClient(
                        _oneformaMcpClient.EndpointUrl, "oneforma_mcp_mobile",
                        Math.Max(1, (int)Math.Ceiling(remaining.TotalMinutes) + 1),
                        mobileStep.CancellationToken, mobileStep.DeadlineUtc);
                    response = await client.CallToolAsync(toolName, arguments);
                }
                else
                {
                    response = await CallMcpToolWithRetry(_oneformaMcpClient, toolName, arguments);
                }

                return ParseToolResponse(response, toolName);
            }
            catch (OperationCanceledException) when (_mobileStep.Value != null)
            {
                throw;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[McpService] oneforma_mcp tool {toolName} call failed: {ex.Message}, " +
                    $"will fall back to LLM script generation");
                return McpToolResult.Failed(ex.Message);
            }
        }

        /// <summary>
        /// 动态获取 oneforma_mcp 工具定义列表 (MCP tools/list)
        ///
        /// 用于 LLM Function Calling 路由，工具增减无需重新编译。
        /// 带缓存: 首次调用从 MCP Server 获取，后续复用 (缓存5分钟过期，确保 MCP Server 工具变更后自动刷新)
        /// </summary>
        private JArray _cachedToolDefinitions;
        private DateTime _cachedToolDefinitionsAt = DateTime.MinValue;
        private static readonly TimeSpan TOOL_DEF_CACHE_TTL = TimeSpan.FromMinutes(5);
        private readonly object _toolDefLock = new object();

        public async Task<JArray> GetOneFormaToolDefinitionsAsync()
        {
            lock (_toolDefLock)
            {
                if (_cachedToolDefinitions != null &&
                    DateTime.Now - _cachedToolDefinitionsAt < TOOL_DEF_CACHE_TTL)
                    return _cachedToolDefinitions;
            }

            if (_oneformaMcpClient == null)
            {
                LogHelper.Warn("[McpService] oneforma_mcp client is NULL, cannot list tools");
                return new JArray();
            }

            try
            {
                var tools = await _oneformaMcpClient.ListToolsAsync();
                LogHelper.Info($"[McpService] Listed {tools.Count} tools from oneforma_mcp");

                lock (_toolDefLock)
                {
                    _cachedToolDefinitions = tools;
                    _cachedToolDefinitionsAt = DateTime.Now;
                }

                return tools;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[McpService] Failed to list oneforma_mcp tools: {ex.Message}");
                return new JArray();
            }
        }

        /// <summary>
        /// IToolDefinitionProvider 显式接口实现
        ///
        /// 通过窄接口只暴露工具定义查询，物理上隔离 PrefetchLayer1Router
        /// 对执行类方法（CallOneFormaToolAsync / McpExecuteScript / McpGetPageHtml 等）的访问。
        /// 详见 specs/MCPPlaywright-Prefetch-Layer1-Advance-Spec.md §3.2 层级 1
        /// </summary>
        Task<JArray> IToolDefinitionProvider.GetToolDefinitionsAsync()
        {
            return GetOneFormaToolDefinitionsAsync();
        }

        /// <summary>
        /// 清除工具定义缓存（当工具调用失败 "Unknown tool" 时调用，强制下次重新获取）
        /// </summary>
        public void InvalidateToolDefinitionCache()
        {
            lock (_toolDefLock)
            {
                if (_cachedToolDefinitions != null)
                {
                    LogHelper.Info("[McpService] Invalidating tool definition cache (tool call failure)");
                    _cachedToolDefinitions = null;
                    _cachedToolDefinitionsAt = DateTime.MinValue;
                }
            }
        }

        /// <summary>
        /// 获取页面 HTML - Phase3 步骤执行前需要获取当前页面 DOM
        ///
        /// 调 playwright_mcp 的 get_page_html 工具 (不导航，仅读取当前页面)
        /// </summary>
        public virtual async Task<string> McpGetPageHtml(string browserId, int isMonitor)
        {
            var client = GetOrCreatePlaywrightClient(browserId);

            if (client == null)
            {
                throw new InvalidOperationException(
                    "playwright_mcp client not initialized, cannot get page HTML");
            }

            var response = await CallMcpToolWithRetry(
                client, "get_page_html",
                new Dictionary<string, object>
                {
                    ["browser_id"] = browserId,
                    ["isMonitor"] = isMonitor,
                    ["runGuid"] = browserId
                });

            return ExtractHtmlFromMcpResponse(response);
        }

        /// <summary>
        /// 执行 Playwright 脚本 - Phase3 核心执行方法
        ///
        /// 无论代码来源 (oneforma_mcp 业务工具生成 / LLM 生成)，
        /// 最终都通过此方法在 playwright_mcp 中执行。
        /// </summary>
        public virtual async Task<JObject> McpExecuteScript(
            string browserId, string code, int isMonitor)
        {
            var client = GetOrCreatePlaywrightClient(browserId);

            if (client == null)
            {
                throw new InvalidOperationException(
                    "playwright_mcp client not initialized, cannot execute script");
            }

            LogHelper.Info(
                $"[McpService] McpExecuteScript: browserId={browserId}, " +
                $"code length={code?.Length ?? 0}, isMonitor={isMonitor}");

            var response = await CallMcpToolWithRetry(client, "execute_script",
                new Dictionary<string, object>
                {
                    ["browser_id"] = browserId,
                    ["code"] = code,
                    ["isMonitor"] = isMonitor,
                    ["runGuid"] = browserId
                });

            /* 从 MCP JSON-RPC 响应中提取工具返回的 JSON
               MCP 协议格式: { "result": { "content": [{"type":"text","text":"{...}"}] } }
               工具返回格式: { "status": "success/error", "html": ..., "error": ... }
            */
            try
            {
                var result = response["result"];
                if (result != null)
                {
                    var isError = result["isError"]?.Value<bool>() ?? false;
                    var text = ExtractTextFromContent(result["content"]);

                    if (!string.IsNullOrEmpty(text))
                    {
                        /* 尝试将文本解析为 JSON (工具返回的原始格式) */
                        if (text.TrimStart().StartsWith("{"))
                        {
                            return JObject.Parse(text);
                        }
                    }

                    if (isError)
                    {
                        return new JObject
                        {
                            ["status"] = "error",
                            ["error"] = text,
                            ["html"] = null,
                            ["img"] = null
                        };
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[McpService] Failed to parse execute_script response: {ex.Message}");
            }

            return response;
        }

        /// <summary>
        /// P-Fix-StartUrl (harness-runtime-executability-precheck): navigate the browser to
        /// <paramref name="url"/> before step 1 executes. Closes the "Select 'Testing Coworker'"
        /// hole where the browser was left at the previous case's URL.
        ///
        /// Mirrors the existing navigation pattern: all browser actions go through
        /// playwright_mcp.execute_script (the same channel used by McpExecuteScript).
        /// The execute_script tool captures url_before/url_after internally and returns them
        /// in its result payload, so this method surfaces them for orchestrator logging.
        ///
        /// wait_until="networkidle" matches the spec requirement (Task 2.3).
        /// </summary>
        /// <param name="browserId">Browser instance ID (= runGuid)</param>
        /// <param name="url">URL to navigate to (declared by TestCaseEntity.StartUrl)</param>
        /// <param name="isMonitor">Monitor mode flag</param>
        /// <returns>JObject with status / previous_url / current_url / error fields</returns>
        public virtual async Task<JObject> McpNavigateToUrlAsync(
            string browserId, string url, int isMonitor)
        {
            if (string.IsNullOrWhiteSpace(url))
            {
                return new JObject
                {
                    ["status"] = "skipped",
                    ["previous_url"] = "",
                    ["current_url"] = "",
                    ["error"] = "url is null/empty"
                };
            }

            // Escape the URL for safe embedding in a Python string literal.
            var escapedUrl = url.Replace("\\", "\\\\").Replace("\"", "\\\"");

            /* The MCP execute_script contract requires an `async def __exec__()`
             * entrypoint (playwright_manager.py awaits loc['__exec__']()) and its
             * SyntaxGuard runs ast.parse() on the decoded script — a top-level
             * `await` fails with "'await' outside function". Wrap the goto the
             * same way step scripts are wrapped.
             *
             * P-Fix-StartUrlReturnString: the return value MUST be a JSON STRING
             * with status=passed/success. playwright_manager._execute_script_on_page
             * only recognizes STRING returns (json.loads → status check) — a dict
             * return (previous `return {"url": page.url}`) lands in the error
             * branch as error={dict}, so a successful navigation was reported as
             * status=error. The "url" field is surfaced at top level via _extra
             * spread and read below as current_url fallback.
             *
             * wait_until="domcontentloaded" (NOT "networkidle"): SPAs with
             * continuous background traffic (polling/websockets, e.g. Dealforce)
             * never reach networkidle — page.goto would throw TimeoutError even
             * though the navigation succeeded. Same rationale as
             * dealforce_login.py do_login Step 3. */
            var code =
                "import asyncio, json\n" +
                "async def __exec__():\n" +
                "    await page.goto(\"" + escapedUrl + "\", wait_until=\"domcontentloaded\")\n" +
                "    return json.dumps({\"status\": \"passed\", \"url\": page.url})\n";

            /* P-Fix-StartUrlEncoding: the MCP execute_script tool base64-decodes the
             * `code` parameter (playwright_tools.py: base64.b64decode(code)) before
             * UTF-8 decoding. All step-execution callers pass base64 (scriptBase64);
             * this method previously passed PLAIN TEXT, so b64decode produced garbage
             * bytes ('utf-8' codec can't decode byte ...) and the StartUrl navigation
             * NEVER executed — the browser stayed on the previous case's URL (e.g.
             * testing_coworker /home), which is exactly the "DealForce case opens
             * Testing Coworker" failure mode. Encode to match the protocol. */
            var codeBase64 = Convert.ToBase64String(
                System.Text.Encoding.UTF8.GetBytes(code));

            LogHelper.Info(
                $"[McpService] McpNavigateToUrlAsync: browserId={browserId}, url={url}");

            var toolResponse = await McpExecuteScript(browserId, codeBase64, isMonitor);

            // execute_script captures url_before internally; url_after is the post-execution URL.
            var previousUrl = toolResponse["url_before"]?.ToString()
                ?? toolResponse["previous_url"]?.ToString()
                ?? "";
            var currentUrl = toolResponse["url_after"]?.ToString()
                ?? toolResponse["url"]?.ToString()
                ?? "";

            return new JObject
            {
                ["status"] = toolResponse["status"] ?? "unknown",
                ["previous_url"] = previousUrl,
                ["current_url"] = currentUrl,
                ["error"] = toolResponse["error"]
            };
        }

        #endregion

        #region ── Phase4: 关闭浏览器 ──

        /// <summary>
        /// 关闭浏览器 - Phase4 使用
        ///
        /// 调 playwright_mcp 的 close_browser 工具
        /// </summary>
        public virtual async Task<JObject> McpCloseBrowser(string browserId, int isMonitor)
        {
            var client = GetOrCreatePlaywrightClient(browserId);

            if (client == null)
            {
                LogHelper.Warn("[McpService] playwright_mcp client is NULL, cannot close browser");
                return new JObject { ["status"] = "skipped" };
            }

            return await CallMcpToolWithRetry(client, "close_browser",
                new Dictionary<string, object>
                {
                    ["browser_id"] = browserId,
                    ["isMonitor"] = isMonitor,
                    ["runGuid"] = browserId
                });
        }

        /// <summary>
        /// Interactive Case Recorder: 开始录制 — 调 playwright_mcp 的 start_recording 工具。
        /// 注入 JS 事件监听器（click/input/change, capture phase）到当前浏览器页面。
        /// 由 RecordingCoordinatorPhase.EnterRecordingAndWaitAsync 在检测到 RecordingInProgress 状态时调用.
        /// (Wave 3 Task 9 Phase 2: moved from OrchestratorStepExecutor.EnterRecordingAndWaitAsync.)
        /// </summary>
        /// <param name="runGuid">运行唯一标识（One-Case-One-Browser session key）</param>
        /// <returns>MCP 工具返回的 JSON：{"status":"success","runGuid":"...","iframe_warning":bool}</returns>
        public virtual async Task<JObject> McpStartRecording(string runGuid)
        {
            LogHelper.Info($"[McpService] McpStartRecording: runGuid={runGuid}");

            var client = GetOrCreatePlaywrightClient(runGuid);

            if (client == null)
            {
                LogHelper.Warn("[McpService] playwright_mcp client is NULL, cannot start recording");
                return new JObject { ["status"] = "error", ["error"] = "playwright_mcp not configured" };
            }

            try
            {
                var response = await CallMcpToolWithRetry(client, "start_recording",
                    new Dictionary<string, object>
                    {
                        ["runGuid"] = runGuid
                    });
                LogHelper.Info($"[McpService] start_recording response: {response}");
                return response;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[McpService] start_recording failed: {ex.Message}");
                return new JObject { ["status"] = "error", ["error"] = ex.Message };
            }
        }

        /// <summary>
        /// Interactive Case Recorder: 停止录制 — 调 playwright_mcp 的 stop_recording 工具。
        /// 移除 JS 监听器，将收集的原始动作通过 LLM 转换为 TestStepItem[]。
        /// 由 RecordingCoordinatorPhase.EnterRecordingAndWaitAsync 在 WaitAsync 返回后调用.
        /// (Wave 3 Task 9 Phase 2: moved from OrchestratorStepExecutor.EnterRecordingAndWaitAsync.)
        /// </summary>
        /// <param name="runGuid">运行唯一标识</param>
        /// <returns>MCP 工具返回的 JSON：{"status":"success","actions":[{step_no,action,expectation,parameter}],"count":N}</returns>
        public virtual async Task<JObject> McpStopRecording(string runGuid)
        {
            LogHelper.Info($"[McpService] McpStopRecording: runGuid={runGuid}");

            var client = GetOrCreatePlaywrightClient(runGuid);

            if (client == null)
            {
                LogHelper.Warn("[McpService] playwright_mcp client is NULL, cannot stop recording");
                return new JObject { ["status"] = "error", ["error"] = "playwright_mcp not configured" };
            }

            try
            {
                var response = await CallMcpToolWithRetry(client, "stop_recording",
                    new Dictionary<string, object>
                    {
                        ["runGuid"] = runGuid
                    });
                LogHelper.Info($"[McpService] stop_recording response: {response}");
                return response;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[McpService] stop_recording failed: {ex.Message}");
                return new JObject { ["status"] = "error", ["error"] = ex.Message, ["actions"] = new JArray(), ["count"] = 0 };
            }
        }

        /// <summary>
        /// P2-L1Verify: 设置当前 step 的元数据，供 MCP execute_script 的 L1 操作确认使用。
        ///
        /// 由 OrchestratorStepExecutor 在每步 execute_script 之前调用，把 wait_navigation
        /// hint 传给 MCP 端。L1 验证在 execute_script 内部统一做，不依赖 LLM 生成的脚本内容。
        /// </summary>
        /// <param name="runGuid">运行唯一标识（One-Case-One-Browser 独立浏览器）</param>
        /// <param name="waitNavigation">是否期望 URL 变化（1=True, 0=False），导航型点击传 1</param>
        /// <param name="stepNo">步骤号（用于日志）</param>
        /// <param name="action">步骤动作描述（用于日志 + 文本推断兜底）</param>
        /// <param name="hintAction">LLM 标准化后的 intent action (P-Fix-L1IntentSingleSource)。
        /// 单一真相源：优先于 action 文本推断使用。空值时回退到文本推断。
        /// 已知值：click / fill / select / verify / navigate / clear / keyboard / wait</param>
        public virtual async Task<JObject> McpSetStepMeta(
            string runGuid, int waitNavigation, int stepNo, string action, string hintAction = "")
        {
            var client = GetOrCreatePlaywrightClient(runGuid);

            if (client == null)
            {
                LogHelper.Warn("[McpService] playwright_mcp client is NULL, cannot set step meta");
                return new JObject { ["success"] = false };
            }

            return await CallMcpToolWithRetry(client, "set_step_meta",
                new Dictionary<string, object>
                {
                    ["runGuid"] = runGuid,
                    ["wait_navigation"] = waitNavigation,
                    ["step_no"] = stepNo,
                    ["action"] = action ?? "",
                    ["hint_action"] = hintAction ?? ""
                });
        }

        /// <summary>
        /// DOM 审计 - Case 失败后调用，捕获当前页面 DOM 选择器状态
        ///
        /// 调 playwright_mcp 的 audit_dom 工具，返回审计结果 JSON
        /// 用于在 view ai analysis 之前提供 DOM 上下文，提升诊断质量
        /// </summary>
        /// <param name="mode">"summary" (default, <2KB) or "full" (all cells' outerHTML, ~50KB, for failure diagnosis)</param>
        public virtual async Task<JObject> McpAuditDom(string browserId, string mode = "summary")
        {
            var client = GetOrCreatePlaywrightClient(browserId);

            if (client == null)
            {
                LogHelper.Warn("[McpService] playwright_mcp client is NULL, cannot audit DOM");
                return new JObject { ["status"] = "skipped", ["error"] = "client not initialized" };
            }

            try
            {
                LogHelper.Info($"[McpService] McpAuditDom: browserId={browserId}, mode={mode}");

                var response = await CallMcpToolWithRetry(client, "audit_dom",
                    new Dictionary<string, object>
                    {
                        ["browser_id"] = browserId,
                        ["runGuid"] = browserId,
                        ["mode"] = mode
                    });

                return ExtractAuditResult(response);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[McpService] McpAuditDom failed (non-fatal): {ex.Message}");
                return new JObject { ["status"] = "error", ["error"] = ex.Message };
            }
        }

        /// <summary>
        /// P7-ControlInspector: 针对失败步骤的 label 定位目标控件并分析其 DOM 容器上下文。
        /// 用于 CapabilityGap DebugInfo，提供与具体控件挂钩的 DOM 诊断（而非全局 selector 计数）。
        /// 返回结构：{ status, found, label, action, strategy, target{...}, container_type, ancestors[], suggested_locator }
        /// </summary>
        public virtual async Task<JObject> McpInspectControl(string browserId, string runGuid, string label, string action)
        {
            var client = GetOrCreatePlaywrightClient(browserId);

            if (client == null)
            {
                LogHelper.Warn("[McpService] playwright_mcp client is NULL, cannot inspect control");
                return new JObject { ["status"] = "skipped", ["error"] = "client not initialized", ["found"] = false };
            }

            try
            {
                var response = await CallMcpToolWithRetry(client, "inspect_control",
                    new Dictionary<string, object>
                    {
                        ["browser_id"] = browserId,
                        ["runGuid"] = runGuid,
                        ["label"] = label ?? "",
                        ["action"] = action ?? ""
                    });

                return ExtractAuditResult(response);
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[McpService] McpInspectControl failed (non-fatal): {ex.Message}");
                return new JObject { ["status"] = "error", ["error"] = ex.Message, ["found"] = false };
            }
        }

        /// <summary>
        /// P0-HealRouter: 快速采集简化版 DOM 信号（&lt; 300ms，不写 DB）。
        /// 用于步骤执行前的 HealRouter 路由决策。
        /// 返回结构：{ "status": "passed", "heal_signal": {...}, "browser_id": "..." }
        /// </summary>
        public virtual async Task<JObject> McpCollectHealSignal(string runGuid)
        {
            var client = GetOrCreatePlaywrightClient(runGuid);

            if (client == null)
            {
                LogHelper.Warn("[McpService] playwright_mcp client is NULL, cannot collect heal signal");
                return new JObject { ["status"] = "skipped", ["error"] = "client not initialized" };
            }

            try
            {
                var response = await CallMcpToolWithRetry(client, "collect_heal_signal",
                    new Dictionary<string, object>
                    {
                        ["browser_id"] = runGuid,
                        ["runGuid"] = runGuid
                    });

                /* 直接返回原始 response，heal_signal 在顶层 */
                return response ?? new JObject { ["status"] = "error", ["error"] = "null response" };
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[McpService] McpCollectHealSignal failed (non-fatal): {ex.Message}");
                return new JObject { ["status"] = "error", ["error"] = ex.Message };
            }
        }

        /// <summary>
        /// P1-VerifyGate: 调用 audit_dom 验证当前页面是否正确。
        ///
        /// 与 McpAuditDom 区别：本方法返回顶层 verify_result 字段（{ok, reason, current_url}），
        /// 而 McpAuditDom 返回 summary 内嵌对象（用于 retry 路径的诊断线索）。
        ///
        /// 调用 audit_dom 时传入 expected_url_substring + project + page_key + step_index，
        /// 让 Python 端做 URL 匹配 + empty_dom 检查 + DB 写入。
        ///
        /// 返回结构：
        ///   { "ok": true/false, "reason": "...", "current_url": "...", "summary": {...} }
        /// </summary>
        public virtual async Task<JObject> McpVerifyPage(string runGuid,
            string expectedUrlSubstring = null,
            string project = "default",
            string pageKey = "default",
            int stepIndex = 0,
            string stepAction = null)
        {
            var client = GetOrCreatePlaywrightClient(runGuid);

            if (client == null)
            {
                LogHelper.Warn("[McpService] playwright_mcp client is NULL, cannot verify page");
                return new JObject { ["ok"] = true, ["reason"] = "client_null_skipped" };
            }

            try
            {
                var args = new Dictionary<string, object>
                {
                    ["browser_id"] = runGuid,
                    ["runGuid"] = runGuid,
                    ["mode"] = "summary",
                    ["project"] = project,
                    ["page_key"] = pageKey,
                    ["step_index"] = stepIndex
                };
                if (!string.IsNullOrEmpty(expectedUrlSubstring))
                {
                    args["expected_url_substring"] = expectedUrlSubstring;
                }
                /* P3-fix: 传 step_action 给 audit_dom 做启发式 URL 反向验证。
                 * 即使无 expectedUrl，也能基于步骤描述检测误跳转：
                 * e.g. action="Click Group=>New group" 但 URL 跳到 policyAnalyticsReport → url_action_mismatch */
                if (!string.IsNullOrEmpty(stepAction))
                {
                    args["step_action"] = stepAction;
                }

                LogHelper.Info(
                    $"[McpService] McpVerifyPage: runGuid={runGuid}, " +
                    $"expectedUrlSubstring={(expectedUrlSubstring ?? "NULL")}, " +
                    $"stepAction={(stepAction ?? "NULL")}, " +
                    $"project={project}, pageKey={pageKey}, stepIndex={stepIndex}");

                var response = await CallMcpToolWithRetry(client, "audit_dom", args);

                /* audit_dom 返回结构：
                 *   { "status": "passed"|"failed", "verify_result": {ok, reason, ...},
                 *     "result": {execute_script 返回}, "browser_id": "..." }
                 * ExtractAuditResult 会递归找 summary/selectors，丢了顶层 verify_result。
                 * 这里直接从原始 response 提取 verify_result（不经过 ExtractAuditResult）。
                 */
                var verifyResult = ExtractVerifyResult(response);
                return verifyResult;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[McpService] McpVerifyPage failed (non-fatal, will not gate): {ex.Message}");
                /* verify 异常不阻塞 case，返回 ok=true 跳过 gate */
                return new JObject { ["ok"] = true, ["reason"] = $"verify_exception: {ex.Message}" };
            }
        }

        /// <summary>
        /// 从 audit_dom MCP 原始响应中提取顶层 verify_result 字段。
        ///
        /// audit_dom 工具返回结构：
        ///   { "status": "passed"|"failed", "verify_result": {"ok": bool, "reason": str, ...},
        ///     "result": {execute_script 返回}, "browser_id": "..." }
        ///
        /// MCP 协议会包装一层 (content/result 等)，需要递归查找。
        /// </summary>
        private static JObject ExtractVerifyResult(JObject response)
        {
            try
            {
                /* 1. 直接在顶层找 verify_result */
                var direct = response["verify_result"] as JObject;
                if (direct != null)
                {
                    return EnrichVerifyResult(direct, response);
                }

                /* 2. 在 result.content[].text 里找 JSON */
                var result = response["result"];
                if (result != null)
                {
                    var text = ExtractTextFromContent(result["content"]);
                    if (!string.IsNullOrEmpty(text) && text.TrimStart().StartsWith("{"))
                    {
                        var parsed = JObject.Parse(text);
                        var inner = parsed["verify_result"] as JObject;
                        if (inner != null)
                        {
                            return EnrichVerifyResult(inner, parsed);
                        }
                        /* 旧版 audit_dom 没有 verify_result 字段，跳过 gate */
                        return new JObject { ["ok"] = true, ["reason"] = "no_verify_field" };
                    }
                }

                /* 3. 找不到 verify_result，跳过 gate（向后兼容） */
                return new JObject { ["ok"] = true, ["reason"] = "verify_result_missing" };
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[McpService] ExtractVerifyResult parse failed: {ex.Message}");
                return new JObject { ["ok"] = true, ["reason"] = $"parse_failed: {ex.Message}" };
            }
        }

        private static JObject EnrichVerifyResult(JObject verifyResult, JObject fullResponse)
        {
            /* 把 summary 也带上，供调用方诊断 */
            var summary = fullResponse["summary"] as JObject;
            if (summary == null)
            {
                /* summary 可能在 result 内层（execute_script 返回） */
                var resultToken = fullResponse["result"];
                if (resultToken is JObject resultObj)
                {
                    summary = resultObj["summary"] as JObject;
                }
            }
            if (summary != null && verifyResult["summary"] == null)
            {
                verifyResult["summary"] = summary;
            }
            return verifyResult;
        }

        /// <summary>
        /// 从 MCP 响应中提取 audit_dom 审计结果。
        ///
        /// MCP 响应结构可能有多层嵌套（execute_script 返回的 result 内含工具 JSON），
        /// 此方法递归查找第一个包含 "summary" 或 "selectors" 字段的 JSON 对象。
        /// </summary>
        private JObject ExtractAuditResult(JObject response)
        {
            try
            {
                /* 优先查找包含审计特征字段的对象 */
                var found = FindFirstWithKeys(response, new[] { "summary", "selectors", "audit_file" });
                if (found != null) return found;

                /* 回退：尝试从 content text 解析 */
                var result = response["result"];
                if (result != null)
                {
                    var text = ExtractTextFromContent(result["content"]);
                    if (!string.IsNullOrEmpty(text) && text.TrimStart().StartsWith("{"))
                    {
                        var parsed = JObject.Parse(text);
                        /* P0-C-Debug: 输出 parsed 顶层 keys 和 result 字段类型 */
                        var parsedKeys = parsed.Properties().Select(p => $"{p.Name}({p.Value.Type})").ToList();
                        LogHelper.Info(
                            $"[ExtractAuditResult-Debug] parsedKeys=[{string.Join(",", parsedKeys)}], " +
                            $"textLength={text.Length}, textHead={text.Substring(0, Math.Min(200, text.Length))}");
                        var innerFound = FindFirstWithKeys(parsed, new[] { "summary", "selectors", "audit_file" });
                        LogHelper.Info(
                            $"[ExtractAuditResult-Debug] FindFirstWithKeys(parsed) => {(innerFound == null ? "null" : "found")}");

                        /* P0-C-Debug: 输出 result 字段的详细内容（无论类型） */
                        var resultToken = parsed["result"];
                        if (resultToken is JObject resultObj)
                        {
                            var resultKeys = resultObj.Properties().Select(p => $"{p.Name}({p.Value.Type})").ToList();
                            LogHelper.Info(
                                $"[ExtractAuditResult-Debug] result is JObject, keys=[{string.Join(",", resultKeys)}], " +
                                $"resultJson={resultObj.ToString(Formatting.None).Substring(0, Math.Min(500, resultObj.ToString(Formatting.None).Length))}");
                        }
                        else if (resultToken != null)
                        {
                            LogHelper.Info(
                                $"[ExtractAuditResult-Debug] result type={resultToken.Type}, value={resultToken.ToString().Substring(0, Math.Min(300, resultToken.ToString().Length))}");
                        }

                        /* P0-C-Fix: audit_dom 工具返回 {status, result(JSON 字符串), browser_id}，
                         * result 字段是 execute_script 返回的 json.dumps(...) 字符串，不是 JObject。
                         * FindFirstWithKeys 只递归 JObject 不解析字符串，需要手动解包。 */
                        if (innerFound == null && parsed["result"] is JValue rv && rv.Type == JTokenType.String)
                        {
                            var innerText = rv.Value<string>();
                            if (!string.IsNullOrEmpty(innerText) && innerText.TrimStart().StartsWith("{"))
                            {
                                try
                                {
                                    var innerParsed = JObject.Parse(innerText);
                                    innerFound = FindFirstWithKeys(innerParsed, new[] { "summary", "selectors", "audit_file" })
                                        ?? innerParsed;
                                }
                                catch
                                {
                                    /* innerText 不是合法 JSON，保持 innerFound=null */
                                }
                            }
                        }

                        return innerFound ?? parsed;
                    }
                }

                return response;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"[McpService] Failed to parse audit_dom response: {ex.Message}");
                return response;
            }
        }

        /// <summary>
        /// 递归查找第一个包含所有指定 key 的 JObject。
        /// </summary>
        private JObject FindFirstWithKeys(JObject obj, string[] keys)
        {
            if (obj == null) return null;

            /* 检查当前对象是否包含任一目标 key */
            foreach (var key in keys)
            {
                if (obj[key] != null)
                {
                    /* 找到包含审计字段的对象，返回完整对象 */
                    return obj;
                }
            }

            /* 递归查找子对象 */
            foreach (var prop in obj.Properties())
            {
                if (prop.Value is JObject child)
                {
                    var found = FindFirstWithKeys(child, keys);
                    if (found != null) return found;
                }
                if (prop.Value is JArray arr)
                {
                    foreach (var item in arr)
                    {
                        if (item is JObject itemObj)
                        {
                            var found = FindFirstWithKeys(itemObj, keys);
                            if (found != null) return found;
                        }
                    }
                }
            }

            return null;
        }

        #endregion

        #region ── P5: Template hash (FastPath stale-cache detection) ──

        /// <summary>
        /// Fetch the current MCP-side template hash from FastAPI /api/template_hash.
        ///
        /// Used by OrchestratorStepExecutor FastPath to filter cached CapabilityLearned
        /// records whose stored hash differs from the current one (forces re-sediment
        /// when templates change).
        ///
        /// Failure semantics:
        ///   - MCP not reachable / HTTP error / parse error → returns "" (wildcard)
        ///   - This is non-fatal: FastPath will treat all records as wildcards
        ///     (pre-P5 behavior) until MCP is reachable again.
        ///   - Warning logged for diagnostics; subsequent FastPath hits will retry.
        ///
        /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P5 (L319-354)
        /// </summary>
        /// <returns>64-char lowercase hex hash, or "" on failure.</returns>
        public virtual async Task<string> GetTemplateHashAsync()
        {
            if (string.IsNullOrEmpty(_fastApiBaseUrl))
            {
                LogHelper.Warn(
                    "[McpService] GetTemplateHashAsync: FastAPI base URL not configured " +
                    "(playwrightMcpEndpoint was null/empty at construction). Returning wildcard.");
                return "";
            }

            try
            {
                if (_templateHashClient == null)
                {
                    _templateHashClient = new HttpClient
                    {
                        Timeout = TimeSpan.FromSeconds(5)  // short timeout — non-critical
                    };
                }

                string url = $"{_fastApiBaseUrl}/api/template_hash";
                var response = await _templateHashClient.GetAsync(url);
                if (!response.IsSuccessStatusCode)
                {
                    LogHelper.Warn(
                        $"[McpService] GetTemplateHashAsync: HTTP {(int)response.StatusCode} " +
                        $"{response.StatusCode} from {url}. Returning wildcard.");
                    return "";
                }

                string body = await response.Content.ReadAsStringAsync();
                var json = JObject.Parse(body);
                string hash = json["template_hash"]?.Value<string>() ?? "";

                /* Validate hash format (64 lowercase hex chars or empty for wildcard). */
                if (!string.IsNullOrEmpty(hash) && hash.Length != 64)
                {
                    LogHelper.Warn(
                        $"[McpService] GetTemplateHashAsync: unexpected hash length " +
                        $"{hash.Length} (expected 64). Hash='{hash}'. Returning wildcard.");
                    return "";
                }

                return hash ?? "";
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[McpService] GetTemplateHashAsync failed (non-fatal, returning wildcard): {ex.Message}");
                return "";
            }
        }

        #endregion

        #region ── MCP 协议调用 (带重试) ──

        private async Task<JObject> CallMcpToolWithRetry(
            McpProtocolClient client, string toolName,
            Dictionary<string, object> arguments)
        {
            Exception lastException = null;
            /* P-SessionRecovery: session-expired recovery is tracked separately from the
             * normal retry budget. A dead session is an infrastructure issue (not a
             * transient tool failure), so resetting it should NOT consume an attempt.
             *
             * Previously the session-recovery catch lived inside the `for` loop, so each
             * session reset burned one of MCP_MAX_RETRIES attempts. If a session died on
             * attempt 3, there was no budget left to actually retry the tool call.
             *
             * Now: a dedicated counter allows up to MAX_SESSION_RECOVERIES session resets
             * that do NOT increment `attempt`. Real retries (timeouts, transient errors)
             * still respect MCP_MAX_RETRIES. */
            const int MAX_SESSION_RECOVERIES = 2;
            int sessionRecoveries = 0;

            int attempt = 0;
            while (attempt < OrchestratorConstants.MCP_MAX_RETRIES)
            {
                try
                {
                    return await client.CallToolAsync(toolName, arguments);
                }
                catch (InvalidOperationException ex) when (
                    IsSessionError(ex) && sessionRecoveries < MAX_SESSION_RECOVERIES)
                {
                    /* P-SessionRecovery: session died (e.g., "Session does not exist",
                     * "session expired", "initialize" errors). Reset the client so the
                     * next CallToolAsync re-initializes, then retry WITHOUT consuming
                     * the retry budget. No delay — session death isn't transient jitter. */
                    sessionRecoveries++;
                    LogHelper.Warn(
                        $"[McpService] MCP session error detected, resetting client and " +
                        $"retrying (session recovery {sessionRecoveries}/{MAX_SESSION_RECOVERIES}, " +
                        $"does NOT consume retry budget): {ex.Message}");
                    client.ResetSession();
                    lastException = ex;
                    /* Do NOT increment attempt; loop again with a fresh session */
                    continue;
                }
                catch (OperationCanceledException ex)
                {
                    /* P-Fix-CanceledRetry: When step timeout fires, the CancellationToken
                     * cancels the HTTP request → OperationCanceledException. Retrying is
                     * pointless (the token is still canceled) and dangerous (the engine's
                     * using-scope may be disposing the HttpClient → "Cannot access a
                     * disposed object" on retry).
                     *
                     * Evidence: runGuid=ea5a5a60 Step2 — attempt 1 "The operation was
                     * canceled", attempts 2+3 "Cannot access a disposed object".
                     *
                     * Fix: do NOT retry on OperationCanceledException. Throw immediately
                     * so the step fails fast and releases the concurrency slot. */
                    LogHelper.Warn(
                        $"[McpService] MCP tool {toolName} call canceled (no retry — " +
                        $"step timeout or Force Stop): {ex.Message}");
                    throw;
                }
                catch (ObjectDisposedException ex)
                {
                    /* P-Fix-CanceledRetry: HttpClient already disposed (engine cleanup
                     * ran after step timeout). Retrying would keep hitting the same
                     * disposed object. Throw immediately. */
                    LogHelper.Warn(
                        $"[McpService] MCP tool {toolName} call failed — HttpClient " +
                        $"already disposed (no retry): {ex.Message}");
                    throw;
                }
                catch (Exception ex)
                {
                    /* P2-Fix: execute_script 的 HttpClient.Timeout 不重试（脚本卡死，重试也卡死）。
                     * 原行为：3 次重试 × 60s = 180s hang，占用并发槽位。
                     * 现行为：直接抛出，让上层（StepExecutor）判定 step failed，释放槽位。
                     * 其他工具（login/audit_dom/inspect_control）的 Timeout 仍重试（可能是网络抖动）。 */
                    bool isHttpTimeout = ex.Message != null && ex.Message.Contains("HttpClient.Timeout");
                    if (isHttpTimeout && toolName == "execute_script")
                    {
                        LogHelper.Warn(
                            $"[McpService] MCP tool {toolName} HttpClient.Timeout (no retry to avoid 3×60s hang): {ex.Message}");
                        throw;
                    }
                    lastException = ex;
                    attempt++;
                    LogHelper.Warn(
                        $"[McpService] MCP tool {toolName} call failed " +
                        $"(attempt {attempt}/{OrchestratorConstants.MCP_MAX_RETRIES}): {ex.Message}");
                    if (attempt < OrchestratorConstants.MCP_MAX_RETRIES)
                        await Task.Delay(OrchestratorConstants.RETRY_DELAY_MS * attempt);
                }
            }

            throw new InvalidOperationException(
                $"MCP tool {toolName} failed after {OrchestratorConstants.MCP_MAX_RETRIES} retries" +
                (sessionRecoveries > 0 ? $" (plus {sessionRecoveries} session recovery/reset(s))" : ""),
                lastException);
        }

        /// <summary>
        /// Determine whether an exception indicates a dead/expired MCP session that
        /// can be recovered by resetting the client and re-initializing.
        ///
        /// P-SessionRecovery: matches the error signatures seen in production:
        ///   - "Session does not exist"  (runGuid=1b3be637 batch run)
        ///   - "session ... expired"     (generic session timeout)
        ///   - "initialize" failures    (handshake rejected)
        ///
        /// Case-insensitive substring match keeps it resilient to wording changes.
        /// </summary>
        private static bool IsSessionError(InvalidOperationException ex)
        {
            if (ex?.Message == null) return false;
            string msg = ex.Message;
            return msg.IndexOf("session", StringComparison.OrdinalIgnoreCase) >= 0
                || msg.IndexOf("does not exist", StringComparison.OrdinalIgnoreCase) >= 0
                || msg.IndexOf("initialize", StringComparison.OrdinalIgnoreCase) >= 0;
        }

        #endregion

        #region ── MCP 响应解析 ──

        private McpToolResult ParseToolResponse(JObject response, string toolName)
        {
            try
            {
                var result = response["result"];
                if (result == null)
                {
                    return McpToolResult.Failed("MCP response missing 'result' field");
                }

                var isError = result["isError"]?.Value<bool>() ?? false;
                if (isError)
                {
                    var errorText = ExtractTextFromContent(result["content"]);
                    LogHelper.Warn(
                        $"[McpService] oneforma_mcp tool {toolName} returned error: {errorText}");
                    return McpToolResult.Failed(errorText);
                }

                var text = ExtractTextFromContent(result["content"]);

                if (text.Contains("operation not supported") || text.Contains("暂不支持该操作"))
                {
                    LogHelper.Warn(
                        $"[McpService] oneforma_mcp tool {toolName} does not support this operation, will fall back to LLM");
                    return McpToolResult.NotSupported(text);
                }

                return McpToolResult.Success(text);
            }
            catch (Exception ex)
            {
                return McpToolResult.Failed($"Failed to parse MCP response: {ex.Message}");
            }
        }

        private static string ExtractTextFromContent(JToken content)
        {
            if (content == null) return "";

            if (content is JArray contentArray)
            {
                var texts = new List<string>();
                foreach (var item in contentArray)
                {
                    if (item["type"]?.ToString() == "text")
                    {
                        texts.Add(item["text"]?.ToString() ?? "");
                    }
                }
                return string.Join("\n", texts);
            }

            return content.ToString();
        }

        private static string ExtractHtmlFromMcpResponse(JObject response)
        {
            var result = response["result"];
            if (result == null) return "";

            var content = result["content"];
            if (content is JArray contentArray)
            {
                foreach (var item in contentArray)
                {
                    if (item["type"]?.ToString() == "text")
                    {
                        var text = item["text"]?.ToString() ?? "";
                        try
                        {
                            var json = JObject.Parse(text);
                            if (json.ContainsKey("html"))
                                return json["html"].ToString();
                        }
                        catch
                        {
                            return text;
                        }
                    }
                }
            }

            return "";
        }

        #endregion
    }
}
