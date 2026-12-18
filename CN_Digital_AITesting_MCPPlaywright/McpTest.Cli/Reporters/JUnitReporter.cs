using System.Collections.Generic;
using System.Xml.Linq;
using McpTest.Cli.Models;

namespace McpTest.Cli.Reporters;

public class JUnitReporter
{
    public async Task GenerateAsync(CliBatchResultModel result, string outputPath)
        {
            var totalDuration = result.Cases.Sum(c => c.DurationSeconds);
            var passedCount = result.Cases.Count(c => c.RunResult == "Success");
            var failedCount = result.Cases.Count(c => c.RunResult == "Failure");
            var cancelledCount = result.Cases.Count(c => c.RunResult == "Cancelled");
            var skippedCount = result.Cases.Count(c => string.IsNullOrEmpty(c.RunResult) || c.RunResult == "Skipped");

            var baseUrl = string.Empty;
            // 从 WebUrl 中提取基础URL（如果存在），将 API 端口 8081 转换为前端端口 85
            if (!string.IsNullOrEmpty(result.WebUrl))
            {
                try
                {
                    var uri = new Uri(result.WebUrl);
                    var port = uri.Port == 8081 ? 85 : uri.Port;
                    baseUrl = $"{uri.Scheme}://{uri.Host}:{port}";
                }
                catch
                {
                    baseUrl = ResolveFrontendBaseUrlFromConfig();
                }
            }
            else
            {
                baseUrl = ResolveFrontendBaseUrlFromConfig();
            }

            var testsuites = new XElement("testsuites",
                new XAttribute("name", $"MCP Test Batch Run {result.BatchRunId}"),
                new XAttribute("tests", result.Summary.Total),
                new XAttribute("failures", result.Summary.Failed),
                new XAttribute("errors", 0),
                new XAttribute("skipped", cancelledCount + skippedCount),
                new XAttribute("time", totalDuration),
                new XAttribute("timestamp", DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ss")));

        var moduleGroups = result.Cases
                .GroupBy(c => c.Module ?? "Uncategorized")
                .OrderBy(g => g.Key)
                .ToList();

            foreach (var moduleGroup in moduleGroups)
            {
                var modulePassed = moduleGroup.Count(c => c.RunResult == "Success");
                var moduleFailed = moduleGroup.Count(c => c.RunResult == "Failure");
                var moduleCancelled = moduleGroup.Count(c => c.RunResult == "Cancelled");
                var moduleSkipped = moduleGroup.Count(c => string.IsNullOrEmpty(c.RunResult) || c.RunResult == "Skipped");
                var moduleDuration = moduleGroup.Sum(c => c.DurationSeconds);

                var testSuite = new XElement("testsuite",
                    new XAttribute("name", moduleGroup.Key),
                    new XAttribute("tests", moduleGroup.Count()),
                    new XAttribute("failures", moduleFailed),
                    new XAttribute("errors", 0),
                    new XAttribute("skipped", moduleCancelled + moduleSkipped),
                    new XAttribute("time", moduleDuration));

                var suiteProperties = new XElement("properties");
                suiteProperties.Add(new XElement("property",
                    new XAttribute("name", "Module"),
                    new XAttribute("value", moduleGroup.Key)));
                suiteProperties.Add(new XElement("property",
                    new XAttribute("name", "Passed"),
                    new XAttribute("value", modulePassed)));
                suiteProperties.Add(new XElement("property",
                    new XAttribute("name", "Failed"),
                    new XAttribute("value", moduleFailed)));
                suiteProperties.Add(new XElement("property",
                    new XAttribute("name", "PassRate"),
                    new XAttribute("value", moduleGroup.Count() > 0 ? 
                        Math.Round((double)modulePassed / moduleGroup.Count() * 100, 2).ToString() : "0")));
                testSuite.Add(suiteProperties);

                foreach (var testCase in moduleGroup.OrderBy(c => c.TestName))
                {
                    var testCaseElement = CreateTestCaseElement(testCase, baseUrl);
                    testSuite.Add(testCaseElement);
                }

                testsuites.Add(testSuite);
            }

            var summarySuite = new XElement("testsuite",
                new XAttribute("name", "__SUMMARY__"),
                new XAttribute("tests", result.Summary.Total),
                new XAttribute("failures", failedCount),
                new XAttribute("errors", 0),
                new XAttribute("skipped", cancelledCount + skippedCount),
                new XAttribute("time", totalDuration));

            var summaryProperties = new XElement("properties");
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "BatchRunId"),
                new XAttribute("value", result.BatchRunId)));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "ProjectId"),
                new XAttribute("value", result.ProjectId?.ToString() ?? "N/A")));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "Status"),
                new XAttribute("value", result.Status ?? "Unknown")));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "WebUrl"),
                new XAttribute("value", result.WebUrl ?? "N/A")));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "TotalTests"),
                new XAttribute("value", result.Summary.Total)));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "Passed"),
                new XAttribute("value", passedCount)));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "Failed"),
                new XAttribute("value", failedCount)));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "Cancelled"),
                new XAttribute("value", cancelledCount)));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "Skipped"),
                new XAttribute("value", skippedCount)));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "PassRate"),
                new XAttribute("value", result.Summary.Total > 0 ?
                    Math.Round((double)passedCount / result.Summary.Total * 100, 2).ToString() : "0")));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "TotalDurationSeconds"),
                new XAttribute("value", totalDuration)));
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "GeneratedAt"),
                new XAttribute("value", DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"))));
            
            var summaryUrl = ConvertToFrontendUrl(result.WebUrl);
            if (!string.IsNullOrEmpty(summaryUrl))
            {
                summaryProperties.Add(new XElement("property",
                    new XAttribute("name", "SummaryUrl"),
                    new XAttribute("value", summaryUrl)));
                summaryProperties.Add(new XElement("property",
                    new XAttribute("name", "SummaryOpenCommand"),
                    new XAttribute("value", $"mcp-test open {summaryUrl} --new-tab")));
            }
            
            var conclusion = failedCount == 0 
                ? "✅ All tests passed successfully. No issues found." 
                : $"❌ {failedCount} test(s) failed. Please review the failed test cases and check the detail links for more information.";
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "Conclusion"),
                new XAttribute("value", conclusion)));
            
            var nextSteps = new List<string>();
            if (failedCount > 0)
            {
                nextSteps.Add("1. Review failed test cases above");
                nextSteps.Add("2. Click detail links to investigate failures");
                nextSteps.Add("3. Fix test issues in the test portal");
                nextSteps.Add("4. Re-run the test batch");
            }
            else
            {
                nextSteps.Add("1. All tests passed, batch run completed successfully");
                nextSteps.Add("2. View summary report for detailed statistics");
            }
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "NextSteps"),
                new XAttribute("value", string.Join(" | ", nextSteps))));
            
            summaryProperties.Add(new XElement("property",
                new XAttribute("name", "InteractiveFlowComplete"),
                new XAttribute("value", "true")));

            summarySuite.Add(summaryProperties);

            testsuites.AddFirst(summarySuite);

            var doc = new XDocument(new XDeclaration("1.0", "UTF-8", null), testsuites);
            await File.WriteAllTextAsync(outputPath, doc.ToString());
        }

    private XElement CreateTestCaseElement(CaseResult testCase, string baseUrl)
        {
            var displayTestId = !string.IsNullOrEmpty(testCase.TestId) && !IsNumeric(testCase.TestId) 
                ? testCase.TestId 
                : (testCase.TestCaseId ?? "N/A");
            var displayName = $"{displayTestId} - {testCase.TestName}";

            var testCaseElement = new XElement("testcase",
                new XAttribute("name", displayName),
                new XAttribute("classname", testCase.Module ?? "Uncategorized"),
                new XAttribute("time", testCase.DurationSeconds),
                new XAttribute("status", testCase.RunResult ?? "Unknown"));

            var properties = new XElement("properties");
            
            string caseDetailUrl = string.Empty;
            if (!string.IsNullOrEmpty(testCase.TestCaseId))
            {
                caseDetailUrl = $"{baseUrl}/suite/Detail/{testCase.TestCaseId}";

                var queryParams = new List<string>();
                if (!string.IsNullOrEmpty(testCase.SuiteId))
                {
                    queryParams.Add($"suiteId={testCase.SuiteId}");
                }
                if (!string.IsNullOrEmpty(testCase.Token))
                {
                    queryParams.Add($"token={testCase.Token}");
                }

                if (queryParams.Any())
                {
                    caseDetailUrl += "?" + string.Join("&", queryParams);
                }
            }
            
            if (!string.IsNullOrEmpty(caseDetailUrl))
            {
                properties.Add(new XElement("property",
                    new XAttribute("name", "DetailUrl"),
                    new XAttribute("value", caseDetailUrl)));
                properties.Add(new XElement("property",
                    new XAttribute("name", "OpenCommand"),
                    new XAttribute("value", $"mcp-test open {caseDetailUrl} --new-tab")));
                properties.Add(new XElement("property",
                    new XAttribute("name", "OpenInNewTab"),
                    new XAttribute("value", "true")));
            }

            if (properties.Elements().Any())
            {
                testCaseElement.Add(properties);
            }

            if (testCase.RunResult == "Failure")
            {
                var failureMessage = testCase.IssueSummary ?? "Test failed";
                var failureDetails = !string.IsNullOrEmpty(testCase.IssueSummary) ? testCase.IssueSummary : "No detailed error information available";

                if (!string.IsNullOrEmpty(caseDetailUrl))
                {
                    failureDetails += $"\n\nView details: {caseDetailUrl} (opens in new tab)";
                }

                testCaseElement.Add(new XElement("failure",
                    new XAttribute("message", failureMessage),
                    new XAttribute("type", "AssertionError"),
                    failureDetails));
            }
            else if (testCase.RunResult == "Cancelled")
            {
                testCaseElement.Add(new XElement("skipped",
                    new XAttribute("message", "Test was cancelled")));
            }
            else if (string.IsNullOrEmpty(testCase.RunResult) || testCase.RunResult == "Skipped")
            {
                testCaseElement.Add(new XElement("skipped",
                    new XAttribute("message", "Test was skipped")));
            }

            return testCaseElement;
        }

        private bool IsNumeric(string value)
        {
            return long.TryParse(value, out _);
        }

        private string ResolveFrontendBaseUrlFromConfig()
        {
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
