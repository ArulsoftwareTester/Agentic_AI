using System;
using System.Collections.Generic;
using System.Net.Http;
using System.Text.Json;
using System.Threading.Tasks;
using YiSha.Util;

namespace YiSha.Service.AIMCPPlaywright
{
    /// <summary>
    /// HTTP consumer for MCP Python diagnostic events.
    /// Fetches popup/dialog/language-switch events from MCP Server and returns them for DebugInfo ingestion.
    /// </summary>
    public class McpLogService
    {
        private static readonly HttpClient _httpClient = new HttpClient
        {
            Timeout = TimeSpan.FromSeconds(3)
        };

        /// <summary>
        /// Fetch diagnostic events from MCP Python server for a given runGuid.
        /// Returns empty list on failure (graceful degradation).
        /// </summary>
        public async Task<List<McpDiagnosticEvent>> GetDiagnosticEventsAsync(string mcpBaseUrl, string runGuid)
        {
            try
            {
                var url = $"{mcpBaseUrl?.TrimEnd('/')}/api/diagnostic_events?run_guid={Uri.EscapeDataString(runGuid)}";
                var response = await _httpClient.GetAsync(url);

                if (!response.IsSuccessStatusCode)
                {
                    LogHelper.Debug($"McpLogService: MCP server returned {response.StatusCode} for runGuid={runGuid}");
                    return new List<McpDiagnosticEvent>();
                }

                var json = await response.Content.ReadAsStringAsync();
                var events = JsonSerializer.Deserialize<List<McpDiagnosticEvent>>(json, new JsonSerializerOptions
                {
                    PropertyNameCaseInsensitive = true
                });

                return events ?? new List<McpDiagnosticEvent>();
            }
            catch (TaskCanceledException)
            {
                LogHelper.Debug($"McpLogService: timeout fetching events for runGuid={runGuid}");
                return new List<McpDiagnosticEvent>();
            }
            catch (Exception ex)
            {
                LogHelper.Debug($"McpLogService: failed to fetch events for runGuid={runGuid}: {ex.Message}");
                return new List<McpDiagnosticEvent>();
            }
        }
    }

    /// <summary>
    /// Diagnostic event from MCP Python server.
    /// </summary>
    public class McpDiagnosticEvent
    {
        public string RunGuid { get; set; }
        public string EventType { get; set; }
        public string Message { get; set; }
        public string Detail { get; set; }
        public string Timestamp { get; set; }
    }
}
