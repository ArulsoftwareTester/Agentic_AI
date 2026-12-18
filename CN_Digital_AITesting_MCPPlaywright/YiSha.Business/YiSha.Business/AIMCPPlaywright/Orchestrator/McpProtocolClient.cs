using System;
using System.Collections.Generic;
using System.Linq;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// MCP 协议客户端 - 通过 JSON-RPC 2.0 over HTTP 调用 MCP Server 的工具
    ///
    /// 对应 Python 侧的两个 MCP Server:
    ///   - playwright_mcp: 挂载于 /api/mcp，提供 execute_script / close_browser / login 等基础设施工具
    ///   - oneforma_mcp:   挂载于 /oneforma/mcp，提供 fill_input / select_option / click_button 等业务操作工具
    ///
    /// MCP streamable_http 协议流程:
    ///   1. POST initialize → 获取 server capabilities + session ID
    ///   2. POST notifications/initialized → 通知客户端就绪
    ///   3. POST tools/call → 调用具体工具
    ///
    /// 对比 REST 调用 (OrchestratorMcpService 旧模式):
    ///   - REST: 只能调 FastAPI 暴露的有限端点 (login / execute_script / close_browser)
    ///   - MCP:  可以调所有注册的 MCP 工具，包括 oneforma_mcp 的 16 个业务工具
    ///   - 速度: MCP 协议和 REST 都是 HTTP，单次调用延迟相当;
    ///           但 MCP 可直接调 oneforma_mcp 业务工具生成确定性代码，省掉 LLM 调用 (5-15s → <1s)
    /// </summary>
    internal class McpProtocolClient : IDisposable
    {
        private readonly HttpClient _httpClient;
        private string _sessionId;
        private int _requestId;
        private readonly string _endpointLabel;
        private readonly CancellationToken _cancellationToken;
        private readonly DateTimeOffset? _stepDeadlineUtc;
        /* P-StatelessHttp: tracks how many times InitializeAsync has been invoked.
         * Used to log "first initialize" vs "re-initialize (stateless)" distinctly,
         * so logs aren't flooded with identical messages on every tools/call. */
        private int _initializeCount;

        /* Task 2 (batch-run-first-step-latency spec): tracks whether the previous
         * CallToolAsync / ListToolsAsync call completed successfully. CallToolAsync
         * skips the JSON-RPC initialize handshake when _sessionId is already set
         * AND the previous call succeeded — saving the ~4.1s handshake cost on
         * every call after the first one in a case / batch.
         *
         * Default true so the very first call (when _sessionId is null) follows
         * the initialize path regardless of this flag. */
        private bool _lastCallSucceeded = true;

        /// <summary>
        /// MCP 端点 URL，例如 http://localhost:8000/api/mcp 或 http://localhost:8000/oneforma/mcp
        /// </summary>
        public string EndpointUrl { get; }

        /// <summary>
        /// 构造 MCP 协议客户端
        /// </summary>
        /// <param name="endpointUrl">MCP streamable_http 端点完整 URL</param>
        /// <param name="endpointLabel">端点标签，用于日志区分 (如 "playwright_mcp" / "oneforma_mcp")</param>
        /// <param name="timeoutMinutes">HTTP 超时时间 (分钟)，默认 10 分钟 (MCP 操作可能很长)</param>
        public McpProtocolClient(string endpointUrl, string endpointLabel, int timeoutMinutes = 10,
            CancellationToken cancellationToken = default, DateTimeOffset? stepDeadlineUtc = null)
        {
            EndpointUrl = endpointUrl.TrimEnd('/');
            _endpointLabel = endpointLabel;
            _cancellationToken = cancellationToken;
            _stepDeadlineUtc = stepDeadlineUtc;
            _requestId = 0;
            _initializeCount = 0;

            _httpClient = new HttpClient
            {
                BaseAddress = new Uri(EndpointUrl),
                Timeout = TimeSpan.FromMinutes(timeoutMinutes)
            };

            /* MCP streamable_http 要求 Accept 同时支持 JSON 和 SSE */
            _httpClient.DefaultRequestHeaders.Accept.Add(
                new MediaTypeWithQualityHeaderValue("application/json"));
            _httpClient.DefaultRequestHeaders.Accept.Add(
                new MediaTypeWithQualityHeaderValue("text/event-stream"));
        }

        /// <summary>
        /// 列出 MCP Server 上所有可用工具
        ///
        /// MCP 协议: POST tools/list → 返回工具列表 (名称 + 描述 + 参数 schema)
        /// 用于动态获取工具定义，无需硬编码
        /// </summary>
        /// <returns>工具列表 JArray，每个元素包含 name/description/inputSchema</returns>
        public async Task<JArray> ListToolsAsync()
        {
            /* Task 2 (batch-run-first-step-latency): skip InitializeAsync when
             * _sessionId is already set AND the previous call succeeded. The
             * ~4.1s JSON-RPC handshake only needs to run once per session; when
             * the server returned a Mcp-Session-Id in a previous response and
             * that call succeeded, the cached session is still valid for the
             * next request. Fall back to re-init when the previous call failed
             * (the cached session may be stale). */
            try
            {
                if (string.IsNullOrEmpty(_sessionId) || !_lastCallSucceeded)
                {
                    await InitializeAsync();
                }

                var request = new
                {
                    jsonrpc = "2.0",
                    method = "tools/list",
                    @params = new { },
                    id = NextId()
                };

                var response = await SendRequestAsync(request);

                if (response.ContainsKey("error"))
                {
                    var error = response["error"];
                    throw new InvalidOperationException(
                        $"MCP tools/list error: [{error?["code"]}] {error?["message"]}");
                }

                var tools = response["result"]?["tools"];
                _lastCallSucceeded = true;
                return tools as JArray ?? new JArray();
            }
            catch
            {
                /* Task 2: any exception (HTTP failure, JSON-RPC error, parse error)
                 * means the cached session may be stale — force the next call to
                 * re-initialize. Re-throw so the caller sees the original error. */
                _lastCallSucceeded = false;
                throw;
            }
        }

        /// <summary>
        /// 调用 MCP 工具 - 核心方法
        ///
        /// 自动处理: 会话初始化 → 工具调用 → 结果解析
        /// 如果会话未初始化或已失效，会自动重新初始化
        /// </summary>
        /// <param name="toolName">MCP 工具名称，如 "execute_script" / "fill_input_by_label_or_placeholder"</param>
        /// <param name="arguments">工具参数字典</param>
        /// <returns>工具返回结果 (JObject)</returns>
        public async Task<JObject> CallToolAsync(string toolName, Dictionary<string, object> arguments)
        {
            /* Task 2 (batch-run-first-step-latency): skip InitializeAsync when
             * _sessionId is already set AND the previous call succeeded.
             *
             * Previous behavior (P-StatelessHttp): every CallToolAsync re-ran the
             * JSON-RPC initialize handshake (~4.1s each) because the stateless
             * HTTP server terminates sessions per request. That cost dominated
             * first-step latency in batch runs.
             *
             * New behavior: the initialize handshake runs only when (a) we have
             * no cached _sessionId yet (first call in this client's lifetime), or
             * (b) the previous call failed (the cached session may be stale or
             * the server may have rotated it). On success, SendRequestAsync
             * captures the Mcp-Session-Id from the response header, so subsequent
             * calls carry the still-valid session and skip the handshake.
             *
             * Failure invariant: _lastCallSucceeded is set to false on any
             * exception or JSON-RPC error path, forcing the next call to
             * re-initialize. */
            try
            {
                if (string.IsNullOrEmpty(_sessionId) || !_lastCallSucceeded)
                {
                    await InitializeAsync();
                }

                var parameters = new JObject
                {
                    ["name"] = toolName,
                    ["arguments"] = JObject.FromObject(arguments)
                };
                if (_stepDeadlineUtc.HasValue)
                {
                    parameters["_meta"] = new JObject
                    {
                        ["step_deadline_unix_ms"] = _stepDeadlineUtc.Value.ToUnixTimeMilliseconds()
                    };
                }
                var request = new
                {
                    jsonrpc = "2.0",
                    method = "tools/call",
                    @params = parameters,
                    id = NextId()
                };

                var response = await SendRequestAsync(request);

                /* 检查 JSON-RPC 错误 */
                if (response.ContainsKey("error"))
                {
                    var error = response["error"];
                    throw new InvalidOperationException(
                        $"MCP tool call error: [{error?["code"]}] {error?["message"]}");
                }

                /* P-PerCaseClient: defensive check — if the response has neither "result"
                 * nor "error", it's an invalid JSON-RPC response (e.g., HTTP 200 with
                 * non-JSON body, or a server-side issue). Previously this returned an empty
                 * JObject silently, causing callers to misinterpret it as success.
                 *
                 * Evidence: runGuid=1b3be637 batch run 2026-08-08 — McpLogin returned an
                 * empty JObject (no "result"/"error"), Phase2 wrote "Browser opened" without
                 * checking response content, Step1 then failed with "Session does not exist". */
                if (!response.ContainsKey("result"))
                {
                    var preview = response.ToString();
                    if (preview.Length > 300) preview = preview.Substring(0, 300) + "...";
                    throw new InvalidOperationException(
                        $"MCP tool '{toolName}' returned invalid response (no 'result' field). " +
                        $"Response: {preview}");
                }

                _lastCallSucceeded = true;
                return response;
            }
            catch
            {
                /* Task 2: any exception (HTTP failure, JSON-RPC error, parse error,
                 * invalid response) means the cached session may be stale — force
                 * the next call to re-initialize. Re-throw so the caller sees the
                 * original error. */
                _lastCallSucceeded = false;
                throw;
            }
        }

        /// <summary>
        /// 初始化 MCP 会话
        ///
        /// MCP 协议要求在调用工具前先初始化会话。
        /// 服务端会在响应头中返回 Mcp-Session-Id，后续请求需携带此 ID。
        ///
        /// P-StatelessHttp: 对于 stateless_http=True 的服务端，每次请求都会
        /// terminate session，因此 CallToolAsync/ListToolsAsync 在每次调用前都
        /// 会触发本方法获取新 session。对于 stateful 服务端，重复 initialize 是
        /// 幂等的（MCP 协议允许随时重新 initialize）。
        /// </summary>
        private async Task InitializeAsync()
        {
            _initializeCount++;

            var initRequest = new
            {
                jsonrpc = "2.0",
                method = "initialize",
                @params = new
                {
                    protocolVersion = "2025-03-26",
                    capabilities = new { },
                    clientInfo = new
                    {
                        name = "csharp-orchestrator",
                        version = "1.0"
                    }
                },
                id = NextId()
            };

            var initResponse = await SendRequestAsync(initRequest);

            /* 从响应头捕获 session ID */
            if (initResponse.ContainsKey("error"))
            {
                LogHelper.Warn(
                    $"[McpProtocolClient:{_endpointLabel}] initialize returned error: " +
                    $"{initResponse["error"]}, attempting to continue tool call");
                /* 某些 stateless 实现可能不需要初始化，不抛异常，继续尝试 */
            }

            /* 发送 initialized 通知 (无 id，不需要响应) */
            var notification = new
            {
                jsonrpc = "2.0",
                method = "notifications/initialized"
            };
            await SendNotificationAsync(notification);

            /* P-StatelessHttp: only log the first initialize verbosely; subsequent
             * re-initializes (stateless mode) use a concise counter line to avoid
             * flooding logs with one message per tools/call. */
            if (_initializeCount == 1)
            {
                LogHelper.Info(
                    $"[McpProtocolClient:{_endpointLabel}] session initialized (first), " +
                    $"sessionId={_sessionId ?? "(none)"}");
            }
            else
            {
                LogHelper.Info(
                    $"[McpProtocolClient:{_endpointLabel}] re-initialize (stateless) #{_initializeCount}, " +
                    $"sessionId={_sessionId ?? "(none)"}");
            }
        }

        /// <summary>
        /// 发送 JSON-RPC 请求并解析响应
        ///
        /// 处理两种响应格式:
        ///   - application/json: 直接解析 JSON-RPC 响应
        ///   - text/event-stream: 从 SSE 事件流中提取 JSON-RPC 响应
        /// </summary>
        private async Task<JObject> SendRequestAsync(object request)
        {
            var json = JsonConvert.SerializeObject(request);
            var content = new StringContent(json, Encoding.UTF8, "application/json");

            var httpRequest = new HttpRequestMessage(HttpMethod.Post, "") { Content = content };

            /* 携带 session ID (如果已有) */
            if (!string.IsNullOrEmpty(_sessionId))
            {
                httpRequest.Headers.Add("Mcp-Session-Id", _sessionId);
            }

            HttpResponseMessage httpResponse;
            try
            {
                httpResponse = await _httpClient.SendAsync(httpRequest, _cancellationToken);
            }
            catch (HttpRequestException ex)
            {
                LogHelper.Error(
                    $"[McpProtocolClient:{_endpointLabel}] HTTP request failed to {EndpointUrl}: {ex.Message}");
                throw;
            }

            /* 从响应头捕获 session ID */
            if (httpResponse.Headers.Contains("Mcp-Session-Id"))
            {
                _sessionId = httpResponse.Headers.GetValues("Mcp-Session-Id").FirstOrDefault();
            }

            if (!httpResponse.IsSuccessStatusCode)
            {
                var errorBody = await httpResponse.Content.ReadAsStringAsync();
                LogHelper.Error(
                    $"[McpProtocolClient:{_endpointLabel}] HTTP {httpResponse.StatusCode} from {EndpointUrl}: {errorBody}");
            }

            httpResponse.EnsureSuccessStatusCode();

            var contentType = httpResponse.Content.Headers.ContentType?.MediaType ?? "";
            var responseBody = await httpResponse.Content.ReadAsStringAsync();

            if (contentType.Contains("text/event-stream"))
            {
                return ParseSseResponse(responseBody);
            }

            return JObject.Parse(responseBody);
        }

        /// <summary>
        /// 发送 JSON-RPC 通知 (无 id，不期望响应)
        /// </summary>
        private async Task SendNotificationAsync(object notification)
        {
            var json = JsonConvert.SerializeObject(notification);
            var content = new StringContent(json, Encoding.UTF8, "application/json");

            var httpRequest = new HttpRequestMessage(HttpMethod.Post, "") { Content = content };

            if (!string.IsNullOrEmpty(_sessionId))
            {
                httpRequest.Headers.Add("Mcp-Session-Id", _sessionId);
            }

            try
            {
                await _httpClient.SendAsync(httpRequest, _cancellationToken);
            }
            catch (OperationCanceledException) when (_cancellationToken.IsCancellationRequested)
            {
                throw;
            }
            catch (Exception ex)
            {
                /* 通知发送失败不影响主流程 */
                LogHelper.Warn(
                    $"[McpProtocolClient:{_endpointLabel}] notification send failed: {ex.Message}");
            }
        }

        /// <summary>
        /// 解析 SSE (Server-Sent Events) 响应
        ///
        /// SSE 格式:
        ///   event: message
        ///   data: {"jsonrpc":"2.0","result":{...},"id":1}
        /// </summary>
        private JObject ParseSseResponse(string sseContent)
        {
            foreach (var line in sseContent.Split('\n'))
            {
                var trimmed = line.Trim();
                if (trimmed.StartsWith("data: "))
                {
                    var json = trimmed.Substring(6);
                    try
                    {
                        var parsed = JObject.Parse(json);
                        /* 跳过通知类型的消息 (没有 id)，寻找对应的响应 */
                        if (parsed.ContainsKey("id") || parsed.ContainsKey("result") || parsed.ContainsKey("error"))
                        {
                            return parsed;
                        }
                    }
                    catch (JsonException)
                    {
                        /* 跳过非 JSON 的 data 行 */
                    }
                }
            }

            throw new InvalidOperationException(
                $"[McpProtocolClient:{_endpointLabel}] no valid JSON-RPC data found in SSE response");
        }

        /// <summary>
        /// 重置会话 (用于连接异常后重新初始化)
        /// </summary>
        public void ResetSession()
        {
            _sessionId = null;
            LogHelper.Info(
                $"[McpProtocolClient:{_endpointLabel}] session reset, next call will re-initialize");
        }

        private int NextId()
        {
            return System.Threading.Interlocked.Increment(ref _requestId);
        }

        public void Dispose()
        {
            _httpClient?.Dispose();
        }
    }
}
