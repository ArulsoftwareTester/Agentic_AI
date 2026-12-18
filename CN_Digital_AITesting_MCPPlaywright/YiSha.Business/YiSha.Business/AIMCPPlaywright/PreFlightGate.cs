using System;
using System.Collections.Generic;
using System.Net.Http;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Shared infrastructure PreFlight gate used by BOTH dispatch paths:
    /// - PostTestCaseToAIAgentJob (AutoJob polling path)
    /// - TestCaseController.TryDirectRunOrchestratorAsync (DirectRun API path)
    ///
    /// Previously only the AutoJob path performed PreFlight probing, so cases
    /// dispatched via the single-case API bypassed infrastructure checks
    /// entirely (spec: harness-phase-charter F1 — unified dispatch gate).
    ///
    /// Probes:
    ///   DB  — SELECT 1 with 5s command timeout.
    ///   MCP — GET {MCP:BaseUrl}/api2/health with 3s HttpClient timeout.
    ///         First successful probe is cached for 5 minutes so concurrent
    ///         dispatches don't stampede the MCP health endpoint.
    ///   LLM — GET {OpenAI:BaseUrl} with 3s timeout.
    ///         401/403 = reachable (auth required, endpoint is up).
    ///         Network error only = unreachable.
    /// </summary>
    public static class PreFlightGate
    {
        // Cache MCP health probe result to avoid HTTP calls during concurrent
        // dispatch. When 10+ cases run concurrently, the MCP server's single
        // uvicorn worker is busy with browser automation and can't respond to
        // health probes within the 3s timeout.
        private static volatile bool _mcpHealthCached = false;
        private static DateTime _mcpHealthCacheTime = DateTime.MinValue;
        private static readonly TimeSpan _mcpHealthCacheTtl = TimeSpan.FromMinutes(5);

        public static async Task<PreFlightResult> CheckAsync(Microsoft.Extensions.Configuration.IConfiguration configuration)
        {
            var result = new PreFlightResult { DbOk = true, McpOk = true, LlmOk = true };
            var reasons = new List<string>();

            // DB probe: SELECT 1 with 5-second command timeout
            try
            {
                var connStr = GlobalContext.SystemConfig.DBConnectionString;
                if (string.IsNullOrEmpty(connStr))
                {
                    result.DbOk = false;
                    reasons.Add("DB: connection string not configured");
                }
                else
                {
                    using var conn = new Microsoft.Data.SqlClient.SqlConnection(connStr);
                    using var cmd = conn.CreateCommand();
                    cmd.CommandText = "SELECT 1";
                    cmd.CommandTimeout = 5;
                    await conn.OpenAsync();
                    await cmd.ExecuteScalarAsync();
                }
            }
            catch (Exception ex)
            {
                result.DbOk = false;
                reasons.Add($"DB: {ex.GetType().Name}: {ex.Message}");
            }

            // MCP probe: GET /api2/health with 3-second timeout.
            // Use cached result if fresh to avoid hitting MCP during concurrent
            // execution. The first successful probe is cached for 5 minutes; subsequent
            // probes within TTL skip the HTTP call entirely.
            try
            {
                if (_mcpHealthCached && (DateTime.UtcNow - _mcpHealthCacheTime) < _mcpHealthCacheTtl)
                {
                    result.McpOk = true;
                }
                else
                {
                    var mcpBaseUrl = configuration?["Orchestrator:MCP:BaseUrl"] ?? "http://localhost:8002";
                    // 8s timeout: the MCP single-worker can take 2s+ to answer even when
                    // idle (observed 2.08s on a healthy /api2/health), so 3s is too tight.
                    using var mcpHttp = new HttpClient { Timeout = TimeSpan.FromSeconds(8) };
                    var mcpResp = await mcpHttp.GetAsync(
                        mcpBaseUrl.TrimEnd('/') + "/api2/health",
                        HttpCompletionOption.ResponseHeadersRead);
                    result.McpOk = mcpResp != null;
                    if (result.McpOk)
                    {
                        _mcpHealthCached = true;
                        _mcpHealthCacheTime = DateTime.UtcNow;
                    }
                }
            }
            catch (Exception ex)
            {
                // Probe failed. Distinguish "MCP busy" from "MCP down":
                // when cases are actively executing (CurrentRunning rows exist),
                // the MCP single-worker is busy with browser automation and can't
                // answer probes — that is expected, not an outage. Evidence-based
                // pass, NOT blind optimism (spec: harness-phase-charter, PreFlight).
                if (await HasActiveExecutionsAsync())
                {
                    result.McpOk = true;
                    LogHelper.Warn(
                        $"MCP probe failed but executions are active (MCP busy): {ex.GetType().Name}: {ex.Message}");
                }
                else
                {
                    result.McpOk = false;
                    reasons.Add($"MCP: {ex.GetType().Name}: {ex.Message}");
                }
            }

            // LLM probe: GET base URL with 8-second timeout.
            // 401/403 = reachable (endpoint is up, auth required).
            // Only network errors (HttpRequestException, TaskCanceledException) = unreachable.
            // P-Fix-PreFlightLlmTimeout (2026-08-30): was 3s — batch run evidence
            // (log 19:52:36, 14 defer give-ups): under 7-way concurrency the LLM
            // endpoint legitimately needs >3s to answer, starving cases into the
            // 3-defer give-up. Aligned with the MCP probe's 8s (same rationale).
            try
            {
                var llmBaseUrl = configuration?["Orchestrator:OpenAI:BaseUrl"] ?? "";
                if (string.IsNullOrEmpty(llmBaseUrl))
                {
                    result.LlmOk = false;
                    reasons.Add("LLM: BaseUrl not configured");
                }
                else
                {
                    using var llmHttp = new HttpClient { Timeout = TimeSpan.FromSeconds(8) };
                    await llmHttp.GetAsync(llmBaseUrl, HttpCompletionOption.ResponseHeadersRead);
                    // Any HTTP status code (including 401/403/404) = endpoint reachable
                    result.LlmOk = true;
                }
            }
            catch (Exception ex)
            {
                result.LlmOk = false;
                reasons.Add($"LLM: {ex.GetType().Name}: {ex.Message}");
            }

            result.FailureReason = string.Join("; ", reasons);
            if (!result.AllOk)
            {
                LogHelper.Warn($"PreFlight gate FAILED (v2-8s): {result.FailureReason}");
            }
            else
            {
                // Deployment marker: proves this build (MCP/LLM 8s + busy-exemption)
                // is the one actually serving traffic.
                LogHelper.Info("PreFlight gate OK (v2-8s build marker)");
            }
            return result;
        }

        /// <summary>
        /// True when at least one case is currently executing (CurrentRunning rows exist).
        /// Used by the MCP probe failure path to distinguish "MCP busy" from "MCP down".
        /// </summary>
        private static async Task<bool> HasActiveExecutionsAsync()
        {
            try
            {
                var connStr = GlobalContext.SystemConfig.DBConnectionString;
                if (string.IsNullOrEmpty(connStr)) return false;
                using var conn = new Microsoft.Data.SqlClient.SqlConnection(connStr);
                using var cmd = conn.CreateCommand();
                cmd.CommandText = "SELECT COUNT(1) FROM TestCaseCurrentRunningEntity WHERE (BaseIsDelete = 0 OR BaseIsDelete IS NULL)";
                cmd.CommandTimeout = 5;
                await conn.OpenAsync();
                return (int)await cmd.ExecuteScalarAsync() > 0;
            }
            catch
            {
                return false;
            }
        }
    }
}
