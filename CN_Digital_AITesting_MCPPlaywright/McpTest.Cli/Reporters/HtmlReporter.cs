using System.Collections.Generic;
using System.Text;
using System.Text.Json;
using McpTest.Cli.Models;

namespace McpTest.Cli.Reporters;

public class HtmlReporter
{
    public async Task GenerateAsync(CliBatchResultModel batchResult, string outputPath)
    {
        var sb = new StringBuilder();
        var baseUrl = GetWebUiBaseUrl();
        
        var totalCases = batchResult.Summary?.Total ?? batchResult.Cases?.Count ?? 0;
        var passedCases = batchResult.Summary?.Passed ?? batchResult.Cases?.Count(c => c.RunResult == "Success") ?? 0;
        var failedCases = batchResult.Summary?.Failed ?? batchResult.Cases?.Count(c => c.RunResult == "Failure" || c.RunResult == "Cancelled") ?? 0;
        var durationSeconds = batchResult.Cases?.Sum(c => c.DurationSeconds) ?? 0;
        
        sb.AppendLine("<!DOCTYPE html>");
        sb.AppendLine("<html lang=\"zh-CN\">");
        sb.AppendLine("<head>");
        sb.AppendLine("    <meta charset=\"UTF-8\">");
        sb.AppendLine("    <meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">");
        sb.AppendLine($"    <title>Test Report - Batch {batchResult.BatchRunId}</title>");
        sb.AppendLine("    <style>");
        sb.AppendLine("        * { box-sizing: border-box; margin: 0; padding: 0; }");
        sb.AppendLine("        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #f0f2f5; min-height: 100vh; }");
        sb.AppendLine("        .container { max-width: 1400px; margin: 0 auto; padding: 20px; }");
        sb.AppendLine("        .header { background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 40px; border-radius: 16px; margin-bottom: 24px; box-shadow: 0 10px 40px rgba(102, 126, 234, 0.3); }");
        sb.AppendLine("        .header h1 { font-size: 32px; margin-bottom: 8px; }");
        sb.AppendLine("        .header .meta { opacity: 0.9; font-size: 14px; }");
        sb.AppendLine("        .header .meta span { margin-right: 24px; }");
        sb.AppendLine("        .summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; margin-bottom: 24px; }");
        sb.AppendLine("        .summary-card { background: white; padding: 24px; border-radius: 12px; box-shadow: 0 2px 12px rgba(0,0,0,0.08); transition: transform 0.2s; }");
        sb.AppendLine("        .summary-card:hover { transform: translateY(-4px); }");
        sb.AppendLine("        .summary-card .label { color: #6b7280; font-size: 14px; margin-bottom: 8px; }");
        sb.AppendLine("        .summary-card .value { font-size: 36px; font-weight: 700; }");
        sb.AppendLine("        .summary-card.total .value { color: #3b82f6; }");
        sb.AppendLine("        .summary-card.passed .value { color: #10b981; }");
        sb.AppendLine("        .summary-card.failed .value { color: #ef4444; }");
        sb.AppendLine("        .summary-card.duration .value { color: #8b5cf6; }");
        sb.AppendLine("        .section { background: white; border-radius: 12px; padding: 24px; margin-bottom: 24px; box-shadow: 0 2px 12px rgba(0,0,0,0.08); }");
        sb.AppendLine("        .section h2 { color: #1f2937; font-size: 20px; margin-bottom: 20px; padding-bottom: 12px; border-bottom: 2px solid #e5e7eb; }");
        sb.AppendLine("        table { width: 100%; border-collapse: collapse; }");
        sb.AppendLine("        th, td { padding: 14px 12px; text-align: left; border-bottom: 1px solid #f3f4f6; }");
        sb.AppendLine("        th { background: #f9fafb; font-weight: 600; color: #374151; font-size: 13px; text-transform: uppercase; letter-spacing: 0.05em; }");
        sb.AppendLine("        tr:hover { background: #f9fafb; }");
        sb.AppendLine("        .status { display: inline-block; padding: 4px 12px; border-radius: 20px; font-size: 12px; font-weight: 600; }");
        sb.AppendLine("        .status.pass { background: #d1fae5; color: #065f46; }");
        sb.AppendLine("        .status.fail { background: #fee2e2; color: #991b1b; }");
        sb.AppendLine("        .status.running { background: #dbeafe; color: #1e40af; }");
        sb.AppendLine("        .status.pending { background: #fef3c7; color: #92400e; }");
        sb.AppendLine("        .detail-link { display: inline-flex; align-items: center; gap: 6px; padding: 8px 16px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; text-decoration: none; border-radius: 8px; font-weight: 500; transition: all 0.2s; }");
        sb.AppendLine("        .detail-link:hover { transform: scale(1.05); box-shadow: 0 4px 12px rgba(102, 126, 234, 0.4); }");
        sb.AppendLine("        .error-msg { color: #dc2626; font-size: 13px; margin-top: 8px; padding: 10px; background: #fef2f2; border-radius: 6px; border-left: 3px solid #ef4444; }");
        sb.AppendLine("        .quick-actions { display: flex; gap: 12px; flex-wrap: wrap; }");
        sb.AppendLine("        .quick-actions a { display: inline-flex; align-items: center; gap: 8px; padding: 12px 24px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; text-decoration: none; border-radius: 8px; font-weight: 500; transition: all 0.2s; }");
        sb.AppendLine("        .quick-actions a:hover { transform: translateY(-2px); box-shadow: 0 6px 20px rgba(102, 126, 234, 0.4); }");
        sb.AppendLine("        .module-summary { margin-top: 20px; padding: 16px; background: #f9fafb; border-radius: 8px; }");
        sb.AppendLine("        .module-summary h3 { color: #374151; margin-bottom: 12px; }");
        sb.AppendLine("        .module-summary ul { list-style: none; }");
        sb.AppendLine("        .module-summary li { padding: 8px 0; border-bottom: 1px solid #e5e7eb; }");
        sb.AppendLine("        .module-summary li:last-child { border-bottom: none; }");
        sb.AppendLine("        .progress-container { display: flex; align-items: center; gap: 12px; }");
        sb.AppendLine("        .progress-bar { flex: 1; height: 10px; background: #e5e7eb; border-radius: 5px; overflow: hidden; }");
        sb.AppendLine("        .progress-bar .fill { height: 100%; border-radius: 5px; transition: width 0.3s; }");
        sb.AppendLine("        .progress-bar .fill.pass { background: linear-gradient(90deg, #10b981, #34d399); }");
        sb.AppendLine("        .progress-bar .fill.fail { background: linear-gradient(90deg, #ef4444, #f87171); }");
        sb.AppendLine("        .progress-text { font-size: 12px; color: #6b7280; min-width: 50px; }");
        sb.AppendLine("        .test-id { font-weight: 600; color: #667eea; }");
        sb.AppendLine("        .module-name { font-weight: 500; }");
        sb.AppendLine("        @media print { body { background: white; } .quick-actions { display: none; } }");
        sb.AppendLine("    </style>");
        sb.AppendLine("</head>");
        sb.AppendLine("<body>");
        sb.AppendLine("    <div class=\"container\">");
        
        // Header
        sb.AppendLine("        <div class=\"header\">");
        sb.AppendLine("            <h1>🧪 Test Report</h1>");
        sb.AppendLine("            <div class=\"meta\">");
        sb.AppendLine($"                <span><strong>Batch Run ID:</strong> {batchResult.BatchRunId}</span>");
        sb.AppendLine($"                <span><strong>Status:</strong> {batchResult.Status ?? "N/A"}</span>");
        sb.AppendLine($"                <span><strong>Generated:</strong> {DateTime.Now:yyyy-MM-dd HH:mm:ss}</span>");
        sb.AppendLine("            </div>");
        sb.AppendLine("        </div>");
        
        // Summary Cards
        sb.AppendLine("        <div class=\"summary\">");
        sb.AppendLine("            <div class=\"summary-card total\">");
        sb.AppendLine("                <div class=\"label\">Total Cases</div>");
        sb.AppendLine($"                <div class=\"value\">{totalCases}</div>");
        sb.AppendLine("            </div>");
        sb.AppendLine("            <div class=\"summary-card passed\">");
        sb.AppendLine("                <div class=\"label\">Passed</div>");
        sb.AppendLine($"                <div class=\"value\">{passedCases}</div>");
        sb.AppendLine("            </div>");
        sb.AppendLine("            <div class=\"summary-card failed\">");
        sb.AppendLine("                <div class=\"label\">Failed</div>");
        sb.AppendLine($"                <div class=\"value\">{failedCases}</div>");
        sb.AppendLine("            </div>");
        sb.AppendLine("            <div class=\"summary-card duration\">");
        sb.AppendLine("                <div class=\"label\">Duration</div>");
        sb.AppendLine($"                <div class=\"value\">{durationSeconds}s</div>");
        sb.AppendLine("            </div>");
        sb.AppendLine("        </div>");
        
        // Failed Cases
        if (batchResult.Cases?.Any(c => c.RunResult == "Failure" || c.RunResult == "Cancelled") == true)
        {
            var failedCasesList = batchResult.Cases.Where(c => c.RunResult == "Failure" || c.RunResult == "Cancelled").ToList();
            
            sb.AppendLine("        <div class=\"section\">");
            sb.AppendLine("            <h2>❌ Failed Test Cases</h2>");
            sb.AppendLine($"            <p style=\"margin-bottom: 16px; color: #6b7280;\">Total: {failedCasesList.Count} failed case(s)</p>");
            
            if (failedCasesList.Any())
            {
                sb.AppendLine("            <table>");
                sb.AppendLine("                <thead>");
                sb.AppendLine("                    <tr><th>#</th><th>TestId</th><th>Test Name</th><th>Module</th><th>Status</th><th>Action</th></tr>");
                sb.AppendLine("                </thead>");
                sb.AppendLine("                <tbody>");
                
                int index = 1;
                foreach (var tc in failedCasesList)
                {
                    var detailUrl = BuildDetailUrl(baseUrl, tc);
                    sb.AppendLine("                    <tr>");
                    sb.AppendLine($"                        <td>{index}</td>");
                    sb.AppendLine($"                        <td class=\"test-id\">{System.Web.HttpUtility.HtmlEncode(tc.TestId ?? tc.TestCaseId ?? "N/A")}</td>");
                    sb.AppendLine($"                        <td>{System.Web.HttpUtility.HtmlEncode(tc.TestName ?? "N/A")}</td>");
                    sb.AppendLine($"                        <td class=\"module-name\">{System.Web.HttpUtility.HtmlEncode(tc.Module ?? "Uncategorized")}</td>");
                    sb.AppendLine($"                        <td><span class=\"status fail\">{tc.RunResult}</span></td>");
                    sb.AppendLine($"                        <td><a href=\"{System.Web.HttpUtility.HtmlEncode(detailUrl)}\" target=\"_blank\" class=\"detail-link\">🔍 View Details →</a></td>");
                    sb.AppendLine("                    </tr>");
                    
                    if (!string.IsNullOrEmpty(tc.IssueSummary))
                    {
                        sb.AppendLine("                    <tr>");
                        sb.AppendLine($"                        <td colspan=\"6\">");
                        sb.AppendLine($"                            <div class=\"error-msg\">💥 {System.Web.HttpUtility.HtmlEncode(tc.IssueSummary)}</div>");
                        sb.AppendLine($"                        </td>");
                        sb.AppendLine("                    </tr>");
                    }
                    
                    index++;
                }
                
                sb.AppendLine("                </tbody>");
                sb.AppendLine("            </table>");
                
                // Summary by Module
                var summaryByModule = failedCasesList.GroupBy(c => c.Module ?? "Uncategorized")
                    .Select(g => new { Module = g.Key, Count = g.Count() })
                    .OrderByDescending(g => g.Count);
                
                if (summaryByModule.Any())
                {
                    sb.AppendLine("            <div class=\"module-summary\">");
                    sb.AppendLine("                <h3>📈 Failure Distribution by Module</h3>");
                    sb.AppendLine("                <ul>");
                    foreach (var group in summaryByModule)
                    {
                        sb.AppendLine($"                    <li><strong>{System.Web.HttpUtility.HtmlEncode(group.Module)}</strong>: {group.Count} failure(s)</li>");
                    }
                    sb.AppendLine("                </ul>");
                    sb.AppendLine("            </div>");
                }
            }
            
            sb.AppendLine("        </div>");
        }
        
        // All Cases
        if (batchResult.Cases?.Any() == true)
        {
            sb.AppendLine("        <div class=\"section\">");
            sb.AppendLine("            <h2>📋 All Test Cases</h2>");
            sb.AppendLine("            <table>");
            sb.AppendLine("                <thead>");
            sb.AppendLine("                    <tr><th>#</th><th>TestId</th><th>Test Name</th><th>Module</th><th>Status</th><th>Duration</th><th>Action</th></tr>");
            sb.AppendLine("                </thead>");
            sb.AppendLine("                <tbody>");
            
            int index = 1;
            foreach (var tc in batchResult.Cases)
            {
                var detailUrl = BuildDetailUrl(baseUrl, tc);
                var statusClass = tc.RunResult switch
                {
                    "Success" => "pass",
                    "Failure" => "fail",
                    "Running" => "running",
                    _ => "pending"
                };
                
                sb.AppendLine("                    <tr>");
                sb.AppendLine($"                        <td>{index}</td>");
                sb.AppendLine($"                        <td class=\"test-id\">{System.Web.HttpUtility.HtmlEncode(tc.TestId ?? tc.TestCaseId ?? "N/A")}</td>");
                sb.AppendLine($"                        <td>{System.Web.HttpUtility.HtmlEncode(tc.TestName ?? "N/A")}</td>");
                sb.AppendLine($"                        <td class=\"module-name\">{System.Web.HttpUtility.HtmlEncode(tc.Module ?? "Uncategorized")}</td>");
                sb.AppendLine($"                        <td><span class=\"status {statusClass}\">{tc.RunResult ?? "Pending"}</span></td>");
                sb.AppendLine($"                        <td>{tc.DurationSeconds}s</td>");
                sb.AppendLine($"                        <td><a href=\"{System.Web.HttpUtility.HtmlEncode(detailUrl)}\" target=\"_blank\" class=\"detail-link\">🔍 View →</a></td>");
                sb.AppendLine("                    </tr>");
                index++;
            }
            
            sb.AppendLine("                </tbody>");
            sb.AppendLine("            </table>");
            sb.AppendLine("        </div>");
        }
        
        // Quick Actions
        var batchDetailUrl = $"{baseUrl}/BatchRun/Detail/{batchResult.BatchRunId}";
        sb.AppendLine("        <div class=\"section\">");
        sb.AppendLine("            <h2>⚡ Quick Actions</h2>");
        sb.AppendLine("            <div class=\"quick-actions\">");
        sb.AppendLine($"                <a href=\"{System.Web.HttpUtility.HtmlEncode(batchDetailUrl)}\" target=\"_blank\">🔍 Open Batch Run Details</a>");
        sb.AppendLine($"                <a href=\"javascript:window.print()\">🖨️ Print Report</a>");
        sb.AppendLine("            </div>");
        sb.AppendLine("        </div>");
        
        sb.AppendLine("    </div>");
        sb.AppendLine("</body>");
        sb.AppendLine("</html>");
        
        var dir = Path.GetDirectoryName(outputPath);
        if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
        {
            Directory.CreateDirectory(dir);
        }
        
        await File.WriteAllTextAsync(outputPath, sb.ToString(), Encoding.UTF8);
    }
    
    /// <summary>
    /// 获取 Web UI 基础 URL
    /// 优先从配置文件中的 WebUiBaseUrl 读取（支持 ${ENV} 占位符），
    /// 若未配置则从 Server 配置转换，最后回退到默认值。
    /// </summary>
    private string GetWebUiBaseUrl()
    {
        try
        {
            var configManager = new Infrastructure.ConfigManager();
            var config = configManager.CurrentConfig;

            // 优先使用 WebUiBaseUrl 配置（前后端约定字段，支持 ${MCP_TEST_WEB_UI_BASE_URL} 占位符）
            var webUiBaseUrl = config.GetResolvedWebUiBaseUrl();
            if (!string.IsNullOrWhiteSpace(webUiBaseUrl))
            {
                return webUiBaseUrl.TrimEnd('/');
            }

            // 降级：使用 Server 配置，端口默认转为 82
            var server = config.GetResolvedServer();
            if (!string.IsNullOrEmpty(server))
            {
                if (Uri.TryCreate(server, UriKind.Absolute, out var uri))
                {
                    // 如果 Server 端口是 8081（API 端口），转换为 85（Web UI 端口）
                    var port = uri.Port == 8081 ? 85 : uri.Port;
                    return $"{uri.Scheme}://{uri.Host}:{port}";
                }
            }

            return GetDefaultWebUiBaseUrl();
        }
        catch
        {
            return GetDefaultWebUiBaseUrl();
        }
    }

    private string GetDefaultWebUiBaseUrl()
    {
        return "http://159.27.51.86:85";
    }
    
    private string BuildDetailUrl(string baseUrl, CaseResult tc)
    {
        if (!string.IsNullOrEmpty(tc.TestCaseId))
        {
            var url = $"{baseUrl}/suite/Detail/{tc.TestCaseId}";

            var queryParams = new List<string>();
            if (!string.IsNullOrEmpty(tc.SuiteId))
            {
                queryParams.Add($"suiteId={tc.SuiteId}");
            }
            if (!string.IsNullOrEmpty(tc.Token))
            {
                queryParams.Add($"token={tc.Token}");
            }

            if (queryParams.Any())
            {
                url += "?" + string.Join("&", queryParams);
            }
            return url;
        }

        return string.Empty;
    }

    private string ConvertToFrontendUrl(string webUrl)
    {
        if (string.IsNullOrEmpty(webUrl))
            return webUrl;

        try
        {
            var uri = new Uri(webUrl);
            var port = uri.Port == 8081 ? 85 : uri.Port;
            var baseUrl = $"{uri.Scheme}://{uri.Host}:{port}";
            var path = uri.AbsolutePath;

            var queryParams = new List<string>();
            var query = uri.Query.TrimStart('?');
            if (!string.IsNullOrEmpty(query))
            {
                foreach (var param in query.Split('&', StringSplitOptions.RemoveEmptyEntries))
                {
                    var kv = param.Split('=', 2);
                    var key = kv[0];
                    if (!key.Equals("token", StringComparison.OrdinalIgnoreCase))
                    {
                        queryParams.Add(param);
                    }
                }
            }

            var url = $"{baseUrl}{path}";
            if (queryParams.Any())
            {
                url += "?" + string.Join("&", queryParams);
            }
            return url;
        }
        catch
        {
            return webUrl;
        }
    }
}
