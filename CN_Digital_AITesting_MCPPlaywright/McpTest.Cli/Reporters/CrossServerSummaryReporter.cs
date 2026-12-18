using System.Text.Json;
using System.Text.Json.Serialization;

namespace McpTest.Cli.Reporters;

public class CrossServerSummaryReporter
{
    public async Task GenerateAsync(List<ServerRunResult> serverResults, string outputPath)
    {
        var report = new CrossServerReport
        {
            GeneratedAt = DateTime.UtcNow,
            TotalServers = serverResults.Count,
            SuccessfulServers = serverResults.Count(r => r.Status == "completed"),
            FailedServers = serverResults.Count(r => r.Status == "error"),
            AggregateSummary = new AggregateSummary
            {
                TotalTests = serverResults.Sum(r => r.Summary?.TotalTests ?? 0),
                Passed = serverResults.Sum(r => r.Summary?.Passed ?? 0),
                Failed = serverResults.Sum(r => r.Summary?.Failed ?? 0)
            },
            ServerResults = serverResults
        };

        report.AggregateSummary.PassRate = report.AggregateSummary.TotalTests > 0
            ? Math.Round((double)report.AggregateSummary.Passed / report.AggregateSummary.TotalTests * 100, 2)
            : 0;

        var dir = Path.GetDirectoryName(outputPath);
        if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
            Directory.CreateDirectory(dir);

        var options = new JsonSerializerOptions
        {
            WriteIndented = true,
            PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
            Converters = { new JsonDateTimeConverter() }
        };

        var json = JsonSerializer.Serialize(report, options);
        await File.WriteAllTextAsync(outputPath, json);

        PrintConsoleSummary(report);
    }

    private void PrintConsoleSummary(CrossServerReport report)
    {
        Console.WriteLine();
        Console.WriteLine("════════════════════════════════════════════════════════════════");
        Console.WriteLine("                   多项目测试结果汇总");
        Console.WriteLine("════════════════════════════════════════════════════════════════");
        Console.WriteLine();

        foreach (var server in report.ServerResults)
        {
            Console.WriteLine($"┌── [{server.ServerName}] ({server.ServerId}) ──────────────");
            var frontendUrl = ConvertToFrontendUrl(server.ServerUrl);
            Console.WriteLine($"│  URL: {frontendUrl}");
            Console.WriteLine($"│  状态: {server.Status}");

            if (server.Summary != null)
            {
                Console.WriteLine($"│  项目: {server.ProjectName ?? "N/A"}");
                Console.WriteLine($"│  BatchRunId: {server.BatchRunId ?? "N/A"}");
                Console.WriteLine($"│  结果: {server.Summary.Passed}通过/{server.Summary.Failed}失败/{server.Summary.TotalTests}总计 ({server.Summary.PassRate}%)");
            }

            if (!string.IsNullOrEmpty(server.Error))
            {
                Console.WriteLine($"│  错误: {server.Error}");
            }

            Console.WriteLine("└──────────────────────────────────────────");
            Console.WriteLine();
        }

        Console.WriteLine("════════════════════════════════════════════════════════════════");
        Console.WriteLine($"汇总: {report.TotalServers}个服务器 | {report.SuccessfulServers}成功/{report.FailedServers}失败");
        Console.WriteLine($"     {report.AggregateSummary.Passed}通过/{report.AggregateSummary.Failed}失败/{report.AggregateSummary.TotalTests}总计 ({report.AggregateSummary.PassRate}% 综合通过率)");
        Console.WriteLine("════════════════════════════════════════════════════════════════");
    }

    private string ConvertToFrontendUrl(string serverUrl)
    {
        if (string.IsNullOrEmpty(serverUrl))
            return serverUrl;

        try
        {
            var uri = new Uri(serverUrl);
            var port = uri.Port == 8081 ? 85 : uri.Port;
            return $"{uri.Scheme}://{uri.Host}:{port}";
        }
        catch
        {
            return serverUrl;
        }
    }
}

public class ServerRunResult
{
    public string ServerId { get; set; }
    public string ServerName { get; set; }
    public string ServerUrl { get; set; }
    public string Status { get; set; }
    public string BatchRunId { get; set; }
    public long? ProjectId { get; set; }
    public string ProjectName { get; set; }
    public ServerTestSummary Summary { get; set; }
    public string Error { get; set; }
}

public class ServerTestSummary
    {
        public int TotalTests { get; set; }
        public int Passed { get; set; }
        public int Failed { get; set; }
        public double PassRate { get; set; }
        public string WebUrl { get; set; }
        public List<FailedTestCase> FailedCases { get; set; } = new();
    }

    public class FailedTestCase
    {
        public long TestCaseId { get; set; }
        public string TestId { get; set; }
        public string TestName { get; set; }
        public string Module { get; set; }
        public string RunResult { get; set; }
        public int DurationSeconds { get; set; }
        public string IssueSummary { get; set; }
        public string SuiteId { get; set; }
        public string DetailUrl { get; set; }
    }

public class CrossServerReport
{
    public DateTime GeneratedAt { get; set; }
    public int TotalServers { get; set; }
    public int SuccessfulServers { get; set; }
    public int FailedServers { get; set; }
    public AggregateSummary AggregateSummary { get; set; }
    public List<ServerRunResult> ServerResults { get; set; } = new();
}

public class AggregateSummary
{
    public int TotalTests { get; set; }
    public int Passed { get; set; }
    public int Failed { get; set; }
    public double PassRate { get; set; }
}
