using System;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    internal class OrchestratorOpenAiService : IDisposable
    {
        private readonly HttpClient _openAiClient;
        private readonly string _openAiApiKey;
        private readonly string _apiType;
        private readonly string _apiVersion;
        private readonly string _deploymentName;

        /// <summary>
        /// Process-level LLM rate limiter (the "queue" the user requested).
        /// Azure OpenAI 429 is a RATE limit (RPM/TPM), not a concurrency limit.
        /// SemaphoreSlim(N) only caps concurrent in-flight calls; if each call takes
        /// 5-15s, N=2 still allows 8-24 calls/min — exceeding gpt-5.2 reasoning
        /// model's low RPM quota. With N=1, calls are serialized: max rate becomes
        /// 60s / call_duration. For gpt-5.2 (~30s/call), that's ~2 RPM — safely
        /// under any quota tier. Browsers stay parallel; only LLM calls queue.
        /// Default = 1; override via LLM_MAX_CONCURRENCY env var.
        /// </summary>
        private static readonly SemaphoreSlim _llmConcurrencyGate = new(
            int.TryParse(Environment.GetEnvironmentVariable("LLM_MAX_CONCURRENCY"), out var c) && c > 0 ? c : 1,
            int.MaxValue);

        /// <summary>
        /// 429-specific exponential backoff delays (seconds).
        /// Azure OpenAI 429 on gpt-5.2 reasoning models can persist 60-120s+
        /// because the quota is shared across all callers on the deployment.
        /// Sequence 30s/60s/120s gives Azure up to 210s total to recover.
        /// P-Fix-429: With STEP_TIMEOUT_SECONDS=120, two retries (30+60=90s)
        /// leave 30s for the LLM call — workable. Retry-After header is
        /// preferred when available (capped to 60s), often shorter than default.
        /// </summary>
        private static readonly int[] _rateLimitBackoffSeconds = { 30, 60, 120 };

        /// <summary>
        /// P3-TimeoutAwareRetry: Minimum remaining step time (seconds) required
        /// to attempt a 429 backoff retry. If the step has less than this
        /// remaining, the LLM call fails fast instead of risking a timeout
        /// during the backoff delay. Spec: harness-pipeline-gap-closure Phase P3.
        /// </summary>
        internal const double MIN_RETRY_TIME = 15.0;

        /// <summary>
        /// P3-TimeoutAwareRetry: Time (seconds) reserved for the LLM call itself
        /// after the backoff delay completes. The backoff is capped to
        /// (remainingSeconds - LLM_CALL_RESERVE) so the retry has room to
        /// complete before the step timeout fires. Spec: harness-pipeline-gap-closure Phase P3.
        /// </summary>
        internal const double LLM_CALL_RESERVE = 10.0;

        /// <summary>
        /// P3-TimeoutAwareRetry: Compute the capped 429 backoff delay given the
        /// step's remaining time budget. Pure function (no side effects) so it
        /// can be unit-tested directly.
        ///
        /// Returns:
        ///   -1  → retry must be SKIPPED (remaining &lt; MIN_RETRY_TIME, or backoff
        ///         would be capped to &lt;= 0, leaving no time for the LLM call)
        ///   &gt;=0 → the backoff delay in seconds to apply before retrying
        ///
        /// Capping rule: backoff = min(retryAfterSeconds, remainingSeconds - LLM_CALL_RESERVE).
        /// If retryAfterSeconds is 0 or negative (header missing/invalid), the
        /// default sequence backoff is used instead (still capped).
        /// </summary>
        /// <param name="retryAfterSeconds">Retry-After header value (seconds). 0 or negative means "use default backoff sequence"</param>
        /// <param name="remainingSeconds">Remaining step time budget (seconds)</param>
        /// <param name="defaultBackoffSeconds">Default backoff for this attempt (from _rateLimitBackoffSeconds). Used when retryAfterSeconds &lt;= 0</param>
        /// <returns>Capped backoff seconds, or -1 to skip retry</returns>
        internal static double ComputeCappedBackoff(double retryAfterSeconds, double remainingSeconds, double defaultBackoffSeconds)
        {
            // Insufficient remaining time → skip retry entirely
            if (remainingSeconds < MIN_RETRY_TIME)
                return -1;

            // Use Retry-After header if valid, otherwise fall back to default sequence
            double backoff = retryAfterSeconds > 0 ? retryAfterSeconds : defaultBackoffSeconds;

            // Cap backoff so the LLM call has room to complete before step timeout
            double maxBackoff = remainingSeconds - LLM_CALL_RESERVE;
            if (backoff > maxBackoff)
                backoff = maxBackoff;

            // If cap left no room for the LLM call, skip retry
            if (backoff <= 0)
                return -1;

            return backoff;
        }

        /// <summary>
        /// Rate limiter used for per-call quota acquisition. Defaults to the
        /// process-wide singleton; unit tests inject a high-quota instance via
        /// the internal constructor so parallel test calls are never blocked
        /// by the shared 10-RPM sliding window (P-Fix-StaleSemaphoreTests:
        /// semaphore tests exhausted the singleton quota and stalled 30s at
        /// TryAcquireWithWaitAsync, masking the behavior under test).
        /// </summary>
        private readonly LlmRateLimitCoordinator _rateLimiter;

        public OrchestratorOpenAiService(HttpClient openAiClient, string openAiApiKey,
            string apiType = "azure", string apiVersion = "2025-04-01-preview",
            string deploymentName = "gpt-5.2")
            : this(openAiClient, openAiApiKey, apiType, apiVersion, deploymentName, null)
        {
        }

        internal OrchestratorOpenAiService(HttpClient openAiClient, string openAiApiKey,
            string apiType, string apiVersion, string deploymentName,
            LlmRateLimitCoordinator rateLimiter)
        {
            _openAiClient = openAiClient;
            _openAiApiKey = openAiApiKey;
            _apiType = apiType ?? "azure";
            _apiVersion = apiVersion ?? "2025-04-01-preview";
            _deploymentName = deploymentName ?? "gpt-5.2";
            _rateLimiter = rateLimiter ?? LlmRateLimitCoordinator.Instance;
        }

        public void Dispose()
        {
            _openAiClient?.Dispose();
        }

        /// <summary>
        /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 1 SubTask 1.2).
        /// Checks whether the LLM rate limit quota for this deployment has remaining
        /// capacity. Used by OrchestratorStepExecutor as a pre-check before invoking
        /// the marker-driven LLM fallback path — if quota is exhausted, the fallback
        /// is skipped entirely (case goes to diagnostic SOP) to avoid 429 errors.
        ///
        /// This is a non-acquiring check (does NOT consume a slot). The actual slot
        /// acquisition happens inside GeneratePlaywrightScript via
        /// LlmRateLimitCoordinator.TryAcquireWithWaitAsync.
        ///
        /// Virtual to allow mocking in unit tests.
        /// </summary>
        /// <returns>True if at least one LLM call slot is available in the current window.</returns>
        public virtual bool IsLlmQuotaAvailable()
        {
            return _rateLimiter.GetRemainingQuota(_deploymentName) > 0;
        }


        /// <summary>
        /// 标准化测试步骤 - 调 OpenAI 将自然语言测试步骤转换为结构化 JSON
        ///
        /// 知识库注入逻辑 (IoC 动态加载):
        ///   1. 根据 projectName 通过 KnowledgeProviderFactory 获取对应的知识库提供者
        ///   2. 从提供者加载知识库文本
        ///   3. 将知识库文本注入到标准化提示词的 {{#context#}} 占位符中
        ///
        /// 路由规则:
        ///   "oneforma" → OneFormaKnowledgeProvider (硬编码知识库)
        ///   其他项目   → DatabaseKnowledgeProvider (从 TermKnowledgeEntity 表加载)
        /// </summary>
        /// <param name="testStepComplete">待标准化的测试步骤文本</param>
        /// <param name="cancellationToken">取消令牌</param>
        /// <param name="projectName">项目名称，用于路由到正确的知识库提供者</param>
        /// <param name="projectId">项目ID，用于数据库查询知识库</param>
        public virtual async Task<string> StandardizeTestSteps(
            string testStepComplete,
            CancellationToken cancellationToken,
            string projectName = null,
            long projectId = 0)
        {
            /* 根据 projectName 动态加载知识库 (IoC 模式) */
            var knowledgeProvider = KnowledgeProviderFactory.GetProvider(projectName);
            var knowledgeContext = await knowledgeProvider.GetKnowledgeAsync(projectId);

            /* 将知识库注入到标准化提示词的 {{#context#}} 占位符中 */
            var systemPrompt = OrchestratorPrompts.STANDARDIZE_SYSTEM.Replace(
                "{{#context#}}", knowledgeContext);

            var messages = new[]
            {
                new { role = "system", content = systemPrompt },
                new { role = "user", content = testStepComplete }
            };

            return await ChatCompletionWithRetry(
                messages, OrchestratorConstants.STANDARDIZE_TEMPERATURE,
                OrchestratorConstants.STANDARDIZE_MAX_TOKENS, cancellationToken);
        }

        public virtual async Task<string> GeneratePlaywrightScript(TestStep step, string html,
            CancellationToken cancellationToken,
            string previousFailureSummary = null,
            string previousFailurePhase = null,
            string previousFailureDetails = null,
            string previousFailedSteps = null,
            string intentHintJson = null,
            string caseContextJson = null,
            string auditClue = null,
            string explorationTrail = null,
            double remainingSeconds = double.MaxValue)
        {
            string truncatedHtml = html.Length > OrchestratorConstants.HTML_TRUNCATE_LENGTH
                ? html.Substring(0, OrchestratorConstants.HTML_TRUNCATE_LENGTH)
                : html;

            var stepObj = new
            {
                step_no = step.StepNo,
                action = step.Action,
                expectation = step.Expectation
            };
            var userPrompt = $"Current test case:{JsonConvert.SerializeObject(stepObj)}\n\nCurrent HTML elements:{truncatedHtml}";

            /* Append previous failure reference (aligned with Dify AIGeneratePlaywright) */
            var hasFailureInfo = !string.IsNullOrEmpty(previousFailureSummary)
                || !string.IsNullOrEmpty(previousFailurePhase)
                || !string.IsNullOrEmpty(previousFailureDetails)
                || !string.IsNullOrEmpty(previousFailedSteps);

            if (hasFailureInfo)
            {
                userPrompt += $"\n\n[Previous Failure Reference] Only use the following non-empty fields to improve this script (selectors, waits, error handling); ignore if all are empty."
                    + $"\nSummary: {previousFailureSummary ?? ""}"
                    + $"\nPhase: {previousFailurePhase ?? ""}"
                    + $"\nDetails: {previousFailureDetails ?? ""}"
                    + $"\nFailed steps (Base64 encoded JSON, decode first): {previousFailedSteps ?? ""}";
            }

            /* P1-AutoHeal: Inject structured intent hint — tells LLM WHAT we're trying to do
             * (context=table/form/page, action=select/click/fill, target_type=dropdown/button) */
            if (!string.IsNullOrEmpty(intentHintJson))
            {
                userPrompt += $"\n\n[Intent Hint] Structured intent for this step (use to pick correct locator strategy):"
                    + $"\n{intentHintJson}";
            }

            /* P1-AutoHeal: Inject case context — tells LLM current page state
             * (open dropdown label, table columns, form labels, current URL) */
            if (!string.IsNullOrEmpty(caseContextJson))
            {
                userPrompt += $"\n\n[Case Context] Current page state from previous steps (use to avoid re-opening dropdowns, pick correct column/label):"
                    + $"\n{caseContextJson}";
            }

            /* P2-AutoHeal: Inject DOM diagnostic clue — tells LLM WHY it failed at DOM level
             * (e.g. "Fluent UI dropdown closed, needs click to expand") */
            if (!string.IsNullOrEmpty(auditClue))
            {
                userPrompt += $"\n\n[DOM Diagnostic Clue] Why the previous script likely failed at DOM level (address this in retry):"
                    + $"\n{auditClue}";
            }

            /* P1-CrossPath: Inject exploration trail — the "fog-of-war map" from MCP tool executor.
             * Tells LLM WHICH selectors were already tried and what they found (or didn't).
             * LLM must NOT repeat these dead-end strategies; try a different approach.
             * Example: [{"strategy":"azc-label","found":0}, {"strategy":"ms-Dropdown","found":3,"visible":0}]
             * → LLM knows 3 ms-Dropdown elements exist but none visible, so it should scroll/wait first. */
            if (!string.IsNullOrEmpty(explorationTrail))
            {
                userPrompt += $"\n\n[MANDATORY - Exploration Trail] The following selector strategies were ALREADY TRIED by the MCP tool executor and FAILED."
                    + $" You MUST NOT repeat these exact strategies. Use a DIFFERENT approach."
                    + $"\nFailed strategies:\n{explorationTrail}"
                    + $"\n\nAlternative strategies to consider (pick the most relevant one):"
                    + $"\n1. If elements exist but not visible → scroll into view first (await element.scroll_into_view_if_needed())"
                    + $"\n2. If dropdown closed → click the dropdown container first to expand options"
                    + $"\n3. If page not loaded → wait for skeleton/spinner to disappear"
                    + $"\n4. If popup blocking → dismiss modal/dialog first"
                    + $"\n5. If wrong page → navigate to correct URL/page first"
                    + $"\n6. If element in iframe → switch to iframe context first"
                    + $"\n7. Use semantic locators (get_by_role, get_by_label, get_by_text) instead of CSS selectors";
            }

            var messages = new[]
            {
                new { role = "system", content = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM },
                new { role = "user", content = userPrompt }
            };

            var response = await ChatCompletionWithRetry(
                messages, OrchestratorConstants.SCRIPT_GEN_TEMPERATURE,
                OrchestratorConstants.SCRIPT_GEN_MAX_TOKENS, cancellationToken,
                remainingSeconds);
            return CleanScript(response);
        }

        /// <summary>
        /// 专用于验证(verify/assert)步骤的脚本生成，提示 LLM 在断言前高亮目标元素约 1 秒钟，然后执行断言。
        /// 使用独立的 Verification System Prompt（更聚焦于断言与高亮行为）。
        /// </summary>
        public virtual async Task<string> GenerateVerificationScript(TestStep step, string html,
            CancellationToken cancellationToken,
            string previousFailureSummary = null,
            string previousFailurePhase = null,
            string previousFailureDetails = null,
            string previousFailedSteps = null,
            string intentHintJson = null,
            string caseContextJson = null,
            string auditClue = null,
            string explorationTrail = null,
            double remainingSeconds = double.MaxValue)
        {
            string truncatedHtml = html.Length > OrchestratorConstants.HTML_TRUNCATE_LENGTH
                ? html.Substring(0, OrchestratorConstants.HTML_TRUNCATE_LENGTH)
                : html;

            var stepObj = new
            {
                step_no = step.StepNo,
                action = step.Action,
                expectation = step.Expectation
            };
            var userPrompt = $"Current test case:{JsonConvert.SerializeObject(stepObj)}\n\nCurrent HTML elements:{truncatedHtml}";

            if (!string.IsNullOrEmpty(intentHintJson))
            {
                userPrompt += $"\n\n[Intent Hint] {intentHintJson}";
            }
            if (!string.IsNullOrEmpty(caseContextJson))
            {
                userPrompt += $"\n\n[Case Context] {caseContextJson}";
            }
            if (!string.IsNullOrEmpty(auditClue))
            {
                userPrompt += $"\n\n[DOM Diagnostic Clue] {auditClue}";
            }
            if (!string.IsNullOrEmpty(explorationTrail))
            {
                userPrompt += $"\n\n[Exploration Trail] {explorationTrail}";
            }

            userPrompt += "\n\nIMPORTANT: This step is a verification/assertion. Generate a Playwright Python script that locates the target element(s) for the expectation, visually highlights the matched element(s) for about 1 second (for example: set a temporary outline or background via element.evaluate and then await page.wait_for_timeout(1000)), then perform the assertion. Keep the script minimal and robust (use get_by_role/get_by_label/get_by_text when possible). Return only the Playwright script code, no explanation.";

            var messages = new[]
            {
                new { role = "system", content = OrchestratorScriptGenPrompt.VERIFICATION_SYSTEM },
                new { role = "user", content = userPrompt }
            };

            var response = await ChatCompletionWithRetry(
                messages, OrchestratorConstants.SCRIPT_GEN_TEMPERATURE,
                OrchestratorConstants.SCRIPT_GEN_MAX_TOKENS, cancellationToken,
                remainingSeconds);
            return CleanScript(response);
        }

        public virtual async Task<string> ChatCompletionWithRetry(object[] messages, double temperature, int maxTokens,
            CancellationToken cancellationToken, double remainingSeconds = double.MaxValue)
        {
            // Throttle concurrent LLM HTTP calls to avoid OpenAI 429 (Too Many Requests).
            // Multiple parallel test cases share this process-level gate; calls queue here,
            // not at the case/browser level, so browser operations stay parallel.
            await _llmConcurrencyGate.WaitAsync(cancellationToken);
            try
            {
                Exception lastException = null;
                for (int attempt = 0; attempt < OrchestratorConstants.LLM_MAX_RETRIES; attempt++)
                {
                    cancellationToken.ThrowIfCancellationRequested();
                    try
                    {
                        // P-Fix-429-PerCall: acquire a sliding-window rate limit slot before
                        // each HTTP call. This prevents exceeding Azure's RPM quota when
                        // multiple cases make LLM calls in parallel. The LlmRateLimitCoordinator
                        // is keyed by deployment name, so all in-flight calls share one bucket.
                        // maxWaitSeconds is bounded to step remaining time to avoid step timeout.
                        int rateLimitWait = (int)Math.Min(30, Math.Max(1, remainingSeconds - LLM_CALL_RESERVE));
                        bool acquired = await _rateLimiter.TryAcquireWithWaitAsync(
                            _deploymentName, rateLimitWait, cancellationToken);
                        if (!acquired)
                        {
                            throw new InvalidOperationException(
                                $"LLM rate limit quota exhausted for deployment '{_deploymentName}', " +
                                $"timed out after {rateLimitWait}s waiting for a slot");
                        }

                        // gpt-5.2 is a reasoning model: requires max_completion_tokens (not max_tokens)
                        var requestBody = new
                        {
                            messages,
                            temperature,
                            max_completion_tokens = maxTokens
                        };

                        var content = new StringContent(
                            JsonConvert.SerializeObject(requestBody),
                            Encoding.UTF8,
                            "application/json");

                        var requestUrl = BuildChatCompletionsUrl();
                        using var request = new HttpRequestMessage(HttpMethod.Post, requestUrl) { Content = content };
                        request.Headers.Add("api-key", _openAiApiKey);

                        var response = await _openAiClient.SendAsync(request, cancellationToken);
                        if (!response.IsSuccessStatusCode)
                        {
                            var respBody = await response.Content.ReadAsStringAsync();
                            // P-Fix-429: Read Retry-After header before throwing (response is disposed on throw).
                            // Azure OpenAI returns Retry-After (seconds or HTTP-date) on 429.
                            // Store in exception Data so the catch block can use it instead of fixed backoff.
                            var ex = new HttpRequestException(
                                $"Response status code does not indicate success: {(int)response.StatusCode} ({response.StatusCode}). {respBody}",
                                null,
                                response.StatusCode);
                            if (response.StatusCode == System.Net.HttpStatusCode.TooManyRequests)
                            {
                                if (response.Headers.RetryAfter != null)
                                {
                                    var delta = response.Headers.RetryAfter.Delta;
                                    var date = response.Headers.RetryAfter.Date;
                                    if (delta.HasValue)
                                        ex.Data["RetryAfterSeconds"] = (int)delta.Value.TotalSeconds;
                                    else if (date.HasValue)
                                        ex.Data["RetryAfterSeconds"] = (int)(date.Value - DateTimeOffset.Now).TotalSeconds;
                                }
                            }
                            throw ex;
                        }

                        var responseBody = await response.Content.ReadAsStringAsync();
                        var json = JObject.Parse(responseBody);
                        var result = json["choices"]?[0]?["message"]?["content"]?.ToString() ?? "";

                        if (string.IsNullOrEmpty(result))
                            throw new InvalidOperationException("OpenAI returned empty content");

                        return result;
                    }
                    catch (OperationCanceledException) { throw; }
                    catch (Exception ex)
                    {
                        lastException = ex;
                        var httpEx = ex as HttpRequestException;
                        bool isRateLimited = httpEx?.StatusCode == System.Net.HttpStatusCode.TooManyRequests;
                        LogHelper.Warn(
                            $"[OpenAiService] LLM call failed (attempt {attempt + 1}/{OrchestratorConstants.LLM_MAX_RETRIES}): {ex.Message}");
                        if (attempt < OrchestratorConstants.LLM_MAX_RETRIES - 1)
                        {
                            int delayMs;
                            if (isRateLimited)
                            {
                                // P-Fix-429: Prefer Retry-After header from Azure (stored in exception Data).
                                // P3-TimeoutAwareRetry: Cap backoff to (remainingSeconds - LLM_CALL_RESERVE)
                                // so the retry doesn't exhaust the step timeout. Skip retry entirely if
                                // remaining time is insufficient (< MIN_RETRY_TIME or cap <= 0).
                                int retryAfter = 0;
                                if (httpEx?.Data?.Contains("RetryAfterSeconds") == true)
                                    retryAfter = (int)httpEx.Data["RetryAfterSeconds"];
                                double defaultBackoff = _rateLimitBackoffSeconds[attempt];
                                double cappedBackoff = ComputeCappedBackoff(retryAfter, remainingSeconds, defaultBackoff);
                                if (cappedBackoff < 0)
                                {
                                    LogHelper.Warn(
                                        $"[OpenAiService] Retry skipped: remaining={remainingSeconds:F1}s < minRetryTime={MIN_RETRY_TIME}s " +
                                        $"(retryAfter={retryAfter}s, default={defaultBackoff:F0}s)");
                                    // Break out of the retry loop — fail fast instead of risking step timeout
                                    break;
                                }
                                delayMs = (int)(cappedBackoff * 1000);
                                bool wasCapped = cappedBackoff < (retryAfter > 0 ? retryAfter : defaultBackoff);
                                LogHelper.Warn(
                                    $"[OpenAiService] 429 rate-limited, backing off {cappedBackoff:F1}s before retry " +
                                    $"(retryAfter={retryAfter}s, remaining={remainingSeconds:F1}s" +
                                    (wasCapped ? ", CAPPED" : "") + ")");
                            }
                            else
                            {
                                delayMs = OrchestratorConstants.RETRY_DELAY_MS * (attempt + 1);
                            }
                            await Task.Delay(delayMs, cancellationToken);
                        }
                    }
                }

                throw new InvalidOperationException(
                    $"LLM call failed after {OrchestratorConstants.LLM_MAX_RETRIES} retries", lastException);
            }
            finally
            {
                _llmConcurrencyGate.Release();
            }
        }

        /// <summary>
        /// 原始 LLM 调用 - 返回完整 JObject 响应 (支持 Function Calling)
        ///
        /// 与 ChatCompletionWithRetry 不同，此方法返回原始 JSON 响应，
        /// 用于 Function Calling 场景 (ToolRouter LLM Agent 路由)
        /// </summary>
        /// <param name="requestBody">完整的请求体 (包含 tools, tool_choice 等)</param>
        /// <param name="cancellationToken">取消令牌</param>
        public virtual async Task<JObject> ChatCompletionRawAsync(
            object requestBody, CancellationToken cancellationToken, double remainingSeconds = double.MaxValue)
        {
            // Throttle concurrent LLM HTTP calls to avoid OpenAI 429 (Too Many Requests).
            await _llmConcurrencyGate.WaitAsync(cancellationToken);
            try
            {
                Exception lastException = null;
                for (int attempt = 0; attempt < OrchestratorConstants.LLM_MAX_RETRIES; attempt++)
                {
                    cancellationToken.ThrowIfCancellationRequested();
                    try
                    {
                        // P-Fix-429-PerCall: acquire a sliding-window rate limit slot before
                        // each HTTP call (same as ChatCompletionWithRetry).
                        int rateLimitWait = (int)Math.Min(30, Math.Max(1, remainingSeconds - LLM_CALL_RESERVE));
                        bool acquired = await _rateLimiter.TryAcquireWithWaitAsync(
                            _deploymentName, rateLimitWait, cancellationToken);
                        if (!acquired)
                        {
                            throw new InvalidOperationException(
                                $"LLM rate limit quota exhausted for deployment '{_deploymentName}', " +
                                $"timed out after {rateLimitWait}s waiting for a slot");
                        }

                        var content = new StringContent(
                            JsonConvert.SerializeObject(requestBody),
                            Encoding.UTF8,
                            "application/json");

                        var requestUrl = BuildChatCompletionsUrl();
                        using var request = new HttpRequestMessage(HttpMethod.Post, requestUrl) { Content = content };
                        request.Headers.Add("api-key", _openAiApiKey);

                        var response = await _openAiClient.SendAsync(request, cancellationToken);
                        if (!response.IsSuccessStatusCode)
                        {
                            var respBody = await response.Content.ReadAsStringAsync();
                            // P-Fix-429: Read Retry-After header before throwing (same as ChatCompletionWithRetry).
                            var ex = new HttpRequestException(
                                $"Response status code does not indicate success: {(int)response.StatusCode} ({response.StatusCode}). {respBody}",
                                null,
                                response.StatusCode);
                            if (response.StatusCode == System.Net.HttpStatusCode.TooManyRequests && response.Headers.RetryAfter != null)
                            {
                                var delta = response.Headers.RetryAfter.Delta;
                                var date = response.Headers.RetryAfter.Date;
                                if (delta.HasValue)
                                    ex.Data["RetryAfterSeconds"] = (int)delta.Value.TotalSeconds;
                                else if (date.HasValue)
                                    ex.Data["RetryAfterSeconds"] = (int)(date.Value - DateTimeOffset.Now).TotalSeconds;
                            }
                            throw ex;
                        }

                        var responseBody = await response.Content.ReadAsStringAsync();
                        var json = JObject.Parse(responseBody);

                        return json;
                    }
                    catch (OperationCanceledException) { throw; }
                    catch (Exception ex)
                    {
                        lastException = ex;
                        var httpEx = ex as HttpRequestException;
                        bool isRateLimited = httpEx?.StatusCode == System.Net.HttpStatusCode.TooManyRequests;
                        LogHelper.Warn(
                            $"[OpenAiService] LLM Raw call failed (attempt {attempt + 1}/{OrchestratorConstants.LLM_MAX_RETRIES}): {ex.Message}");
                        if (attempt < OrchestratorConstants.LLM_MAX_RETRIES - 1)
                        {
                            int delayMs;
                            if (isRateLimited)
                            {
                                // P3-TimeoutAwareRetry: Same time-budget-aware capping as ChatCompletionWithRetry.
                                int retryAfter = 0;
                                if (httpEx?.Data?.Contains("RetryAfterSeconds") == true)
                                    retryAfter = (int)httpEx.Data["RetryAfterSeconds"];
                                double defaultBackoff = _rateLimitBackoffSeconds[attempt];
                                double cappedBackoff = ComputeCappedBackoff(retryAfter, remainingSeconds, defaultBackoff);
                                if (cappedBackoff < 0)
                                {
                                    LogHelper.Warn(
                                        $"[OpenAiService] Retry skipped: remaining={remainingSeconds:F1}s < minRetryTime={MIN_RETRY_TIME}s " +
                                        $"(retryAfter={retryAfter}s, default={defaultBackoff:F0}s)");
                                    break;
                                }
                                delayMs = (int)(cappedBackoff * 1000);
                                bool wasCapped = cappedBackoff < (retryAfter > 0 ? retryAfter : defaultBackoff);
                                LogHelper.Warn(
                                    $"[OpenAiService] 429 rate-limited, backing off {cappedBackoff:F1}s before retry " +
                                    $"(retryAfter={retryAfter}s, remaining={remainingSeconds:F1}s" +
                                    (wasCapped ? ", CAPPED" : "") + ")");
                            }
                            else
                            {
                                delayMs = OrchestratorConstants.RETRY_DELAY_MS * (attempt + 1);
                            }
                            await Task.Delay(delayMs, cancellationToken);
                        }
                    }
                }

                throw new InvalidOperationException(
                    $"LLM Raw call failed after {OrchestratorConstants.LLM_MAX_RETRIES} retries", lastException);
            }
            finally
            {
                _llmConcurrencyGate.Release();
            }
        }

        private static string CleanScript(string script)
        {
            script = script.Trim();
            if (script.StartsWith("```python", StringComparison.OrdinalIgnoreCase))
                script = script.Substring(9);
            else if (script.StartsWith("```", StringComparison.OrdinalIgnoreCase))
                script = script.Substring(3);

            if (script.EndsWith("```", StringComparison.OrdinalIgnoreCase))
                script = script.Substring(0, script.Length - 3);

            return script.Trim();
        }

        /// <summary>
        /// Build chat completions URL based on API type.
        /// Azure OpenAI: /openai/deployments/{deployment}/chat/completions?api-version={version}
        /// Standard OpenAI: /v1/chat/completions
        /// </summary>
        private string BuildChatCompletionsUrl()
        {
            if (string.Equals(_apiType, "azure", StringComparison.OrdinalIgnoreCase))
            {
                return $"/openai/deployments/{_deploymentName}/chat/completions?api-version={_apiVersion}";
            }

            return "/v1/chat/completions";
        }
    }
}