using McpTest.Cli.Models;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace McpTest.Cli.Reporters;

public class SummaryReporter
{
    public async Task GenerateAsync(CliBatchResultModel result, string outputPath)
    {
        if (result == null)
        {
            throw new ArgumentNullException(nameof(result));
        }

        var testCases = new List<TestCaseSummary>();
        int passed = 0, failed = 0, cancelled = 0, skipped = 0;
        var baseUrl = ResolveFrontendBaseUrl(null);

        foreach (var caseResult in result.Cases)
        {
            string webUrl = string.Empty;
            if (!string.IsNullOrEmpty(caseResult.TestCaseId))
            {
                webUrl = $"{baseUrl}/suite/Detail/{caseResult.TestCaseId}";

                var queryParams = new List<string>();
                if (!string.IsNullOrEmpty(caseResult.SuiteId))
                {
                    queryParams.Add($"suiteId={caseResult.SuiteId}");
                }
                if (!string.IsNullOrEmpty(caseResult.Token))
                {
                    queryParams.Add($"token={caseResult.Token}");
                }

                if (queryParams.Any())
                {
                    webUrl += "?" + string.Join("&", queryParams);
                }
            }

            var testCase = new TestCaseSummary
            {
                Id = caseResult.TestCaseId ?? "",
                TestId = caseResult.TestId ?? "",
                TestName = caseResult.TestName ?? "",
                Module = caseResult.Module ?? "",
                Status = caseResult.RunResult ?? "",
                Duration = caseResult.DurationSeconds,
                IssueSummary = caseResult.IssueSummary ?? "",
                WebUrl = webUrl,
                SuiteId = caseResult.SuiteId ?? "",
                StartTime = caseResult.StartRunTime,
                EndTime = caseResult.EndRunTime,
                CommitSha = caseResult.CommitSha,
                Branch = caseResult.Branch
            };

            testCases.Add(testCase);

            switch (testCase.Status?.ToLowerInvariant())
            {
                case "success":
                case "passed":
                    passed++;
                    break;
                case "failed":
                case "failure":
                    failed++;
                    break;
                case "cancelled":
                case "canceled":
                    cancelled++;
                    break;
                case "skipped":
                    skipped++;
                    break;
            }
        }

        var moduleStats = testCases
            .GroupBy(t => t.Module)
            .Select(g => new ModuleSummary
            {
                ModuleName = g.Key,
                Total = g.Count(),
                Passed = g.Count(t => t.Status?.Equals("Success", StringComparison.OrdinalIgnoreCase) == true),
                Failed = g.Count(t => t.Status?.Equals("Failure", StringComparison.OrdinalIgnoreCase) == true),
                Cancelled = g.Count(t => t.Status?.Equals("Cancelled", StringComparison.OrdinalIgnoreCase) == true)
            })
            .OrderBy(m => m.ModuleName)
            .ToList();

        var summary = new TestSummaryReport
        {
            GeneratedAt = DateTime.UtcNow,
            BatchRunId = result.BatchRunId,
            Status = result.Status,
            WebUrl = baseUrl,
            ProjectId = result.ProjectId,
            TotalTests = testCases.Count,
            Passed = passed,
            Failed = failed,
            Cancelled = cancelled,
            Skipped = skipped,
            PassRate = testCases.Count > 0 ? Math.Round((double)passed / testCases.Count * 100, 2) : 0,
            TestCases = testCases,
            ModuleSummaries = moduleStats,
            FailedCases = testCases.Where(t => 
                t.Status?.Equals("Failure", StringComparison.OrdinalIgnoreCase) == true).ToList(),
            PassedCases = testCases.Where(t => 
                t.Status?.Equals("Success", StringComparison.OrdinalIgnoreCase) == true).ToList()
        };

        var options = new JsonSerializerOptions
        {
            WriteIndented = true,
            PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
            Converters = { new JsonDateTimeConverter() }
        };

        var reportJson = JsonSerializer.Serialize(summary, options);
        await File.WriteAllTextAsync(outputPath, reportJson);
    }

    private string ResolveFrontendBaseUrl(string webUrl)
    {
        if (!string.IsNullOrEmpty(webUrl))
        {
            try
            {
                var uri = new Uri(webUrl);
                var port = uri.Port == 8081 ? 85 : uri.Port;
                return $"{uri.Scheme}://{uri.Host}:{port}";
            }
            catch
            {
            }
        }

        try
        {
            var configManager = new Infrastructure.ConfigManager();
            var config = configManager.CurrentConfig;

            var webUiBaseUrl = config.GetResolvedWebUiBaseUrl();
            if (!string.IsNullOrWhiteSpace(webUiBaseUrl))
            {
                return webUiBaseUrl.TrimEnd('/');
            }

            if (config.Servers?.Any() == true)
            {
                var server = config.Servers.First();
                if (!string.IsNullOrEmpty(server.FrontendUrl))
                    return server.FrontendUrl.TrimEnd('/');
            }

            if (!string.IsNullOrEmpty(config.Server))
            {
                var uri = new Uri(config.Server);
                var port = uri.Port == 8081 ? 85 : uri.Port;
                return $"{uri.Scheme}://{uri.Host}:{port}";
            }
        }
        catch
        {
        }
        return "http://159.27.51.86:85";
    }

    private string ConvertToFrontendUrl(string webUrl)
    {
        if (string.IsNullOrEmpty(webUrl))
            return string.Empty;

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

public class JsonDateTimeConverter : JsonConverter<DateTime?>
{
    public override DateTime? Read(ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options)
    {
        if (reader.TokenType == JsonTokenType.String)
        {
            if (DateTime.TryParse(reader.GetString(), out var date))
                return date;
        }
        return null;
    }

    public override void Write(Utf8JsonWriter writer, DateTime? value, JsonSerializerOptions options)
    {
        if (value.HasValue)
            writer.WriteStringValue(value.Value.ToString("yyyy-MM-dd HH:mm:ss"));
        else
            writer.WriteNullValue();
    }
}

public class TestSummaryReport
{
    [JsonPropertyName("generatedAt")]
    public DateTime GeneratedAt { get; set; }

    [JsonPropertyName("batchRunId")]
    public string BatchRunId { get; set; } = "";

    [JsonPropertyName("status")]
    public string Status { get; set; } = "";

    [JsonPropertyName("webUrl")]
    public string WebUrl { get; set; } = "";

    [JsonPropertyName("projectId")]
    public long? ProjectId { get; set; }

    [JsonPropertyName("totalTests")]
    public int TotalTests { get; set; }

    [JsonPropertyName("passed")]
    public int Passed { get; set; }

    [JsonPropertyName("failed")]
    public int Failed { get; set; }

    [JsonPropertyName("cancelled")]
    public int Cancelled { get; set; }

    [JsonPropertyName("skipped")]
    public int Skipped { get; set; }

    [JsonPropertyName("passRate")]
    public double PassRate { get; set; }

    [JsonPropertyName("testCases")]
    public List<TestCaseSummary> TestCases { get; set; } = new();

    [JsonPropertyName("moduleSummaries")]
    public List<ModuleSummary> ModuleSummaries { get; set; } = new();

    [JsonPropertyName("failedCases")]
    public List<TestCaseSummary> FailedCases { get; set; } = new();

    [JsonPropertyName("passedCases")]
    public List<TestCaseSummary> PassedCases { get; set; } = new();
}

public class ModuleSummary
{
    [JsonPropertyName("moduleName")]
    public string ModuleName { get; set; } = "";

    [JsonPropertyName("total")]
    public int Total { get; set; }

    [JsonPropertyName("passed")]
    public int Passed { get; set; }

    [JsonPropertyName("failed")]
    public int Failed { get; set; }

    [JsonPropertyName("cancelled")]
    public int Cancelled { get; set; }

    [JsonPropertyName("passRate")]
    public double PassRate => Total > 0 ? Math.Round((double)Passed / Total * 100, 2) : 0;
}

public class TestCaseSummary
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = "";

    [JsonPropertyName("testId")]
    public string TestId { get; set; } = "";

    [JsonPropertyName("testName")]
    public string TestName { get; set; } = "";

    [JsonPropertyName("module")]
    public string Module { get; set; } = "";

    [JsonPropertyName("status")]
    public string Status { get; set; } = "";

    [JsonPropertyName("duration")]
    public int Duration { get; set; }

    [JsonPropertyName("issueSummary")]
    public string IssueSummary { get; set; } = "";

    [JsonPropertyName("webUrl")]
    public string WebUrl { get; set; } = "";

    [JsonPropertyName("suiteId")]
    public string SuiteId { get; set; } = "";

    [JsonPropertyName("startTime")]
    public DateTime? StartTime { get; set; }

    [JsonPropertyName("endTime")]
    public DateTime? EndTime { get; set; }

    [JsonPropertyName("commitSha")]
    public string CommitSha { get; set; } = "";

    [JsonPropertyName("branch")]
    public string Branch { get; set; } = "";
}
