using McpTest.Cli.Infrastructure;
using McpTest.Cli.Models;
using McpTest.Cli.Reporters;

namespace McpTest.Cli.Commands;

public class RunCommand
{
    public async Task<int> ExecuteAsync(long projectId, string modules, string suiteId,
        string testCaseIds, long environmentId, bool wait, int timeout, string callbackUrl,
        string configPath = null, bool headless = false, bool ciMode = false, string projectName = null,
        string serverRef = null, bool allServers = false, bool allProjects = false, string projects = null)
    {
        try
        {
            var configManager = string.IsNullOrEmpty(configPath) ? new ConfigManager() : new ConfigManager(configPath);
            var config = configManager.CurrentConfig;

            if ((projectId > 0 || !string.IsNullOrEmpty(projectName)) && !string.IsNullOrEmpty(projects))
            {
                throw new InvalidOperationException("Cannot use both --project and --projects together.");
            }

            if (allServers)
            {
                return await ExecuteAllServersAsync(configManager, projectId, modules, suiteId,
                    testCaseIds, environmentId, wait, timeout, callbackUrl, headless, ciMode, projectName);
            }

            if (allProjects || !string.IsNullOrEmpty(projects))
            {
                return await ExecuteAllProjectsAsync(configManager, modules, suiteId,
                    testCaseIds, environmentId, wait, timeout, callbackUrl, headless, ciMode, serverRef, projects);
            }

            var serverManager = new ServerManager(configManager);
            var server = serverManager.ResolveServer(serverRef);
            var apiKey = serverManager.ResolveApiKey(server);
            var resolvedUrl = config.ResolveEnvVars(server.Url);
            var effectiveTimeout = timeout > 0 ? timeout : config.Run.Timeout;
            var client = ApiClient.Create(resolvedUrl, apiKey, effectiveTimeout);

            return await ExecuteForServerAsync(server, serverManager, client, config,
                projectId, modules, suiteId, testCaseIds, environmentId, wait, timeout, callbackUrl,
                headless, ciMode, projectName);
        }
        catch (UnauthorizedAccessException ex)
        {
            Console.Error.WriteLine($"✗ Unauthorized: {ex.Message}");
            return ExitCodes.NotAuthenticated;
        }
        catch (InvalidOperationException ex)
        {
            Console.Error.WriteLine($"✗ Error: {ex.Message}");
            return ExitCodes.InvalidArgs;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"✗ Error: {ex.Message}");
            return ExitCodes.Error;
        }
    }

    private async Task<int> ExecuteAllServersAsync(ConfigManager configManager, long projectId, string modules,
        string suiteId, string testCaseIds, long environmentId, bool wait, int timeout, string callbackUrl,
        bool headless, bool ciMode, string projectName)
    {
        var serverManager = new ServerManager(configManager);
        var servers = serverManager.GetAllServers();
        if (!servers.Any())
            throw new InvalidOperationException("No servers configured. Run 'mcp-test servers add'.");

        var config = configManager.CurrentConfig;
        var results = new List<ServerRunResult>();

        foreach (var server in servers)
        {
            var runResult = new ServerRunResult
            {
                ServerId = server.Id,
                ServerName = server.Name,
                ServerUrl = server.Url,
                Status = "error"
            };

            _lastServerSummary = null;

            try
            {
                Console.WriteLine();
                Console.WriteLine($"════════════════════════════════════════════════════════════════");
                Console.WriteLine($"  服务器: {server.Name} ({server.Id})");
                Console.WriteLine($"  URL: {server.Url}");
                Console.WriteLine($"════════════════════════════════════════════════════════════════");

                var apiKey = serverManager.ResolveApiKey(server);
                var resolvedUrl = config.ResolveEnvVars(server.Url);
                var effectiveTimeout = timeout > 0 ? timeout : config.Run.Timeout;
                var client = ApiClient.Create(resolvedUrl, apiKey, effectiveTimeout);

                var exitCode = await ExecuteForServerAsync(server, serverManager, client, config,
                    projectId, modules, suiteId, testCaseIds, environmentId, true, timeout, callbackUrl,
                    headless, ciMode, projectName, server.Id);

                runResult.Status = (exitCode == ExitCodes.Success || exitCode == ExitCodes.TestFailed) ? "completed" : "error";
                runResult.BatchRunId = _lastBatchRunId;
                runResult.ProjectId = projectId > 0 ? projectId : null;
                runResult.ProjectName = projectName;
                runResult.Summary = _lastServerSummary;
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine($"✗ Server '{server.Id}' failed: {ex.Message}");
                runResult.Error = ex.Message;
            }

            results.Add(runResult);
        }

        var artifactDir = config.Reporting.ArtifactDir;
        if (!Directory.Exists(artifactDir))
            Directory.CreateDirectory(artifactDir);

        var crossServerReporter = new CrossServerSummaryReporter();
        var summaryPath = Path.Combine(artifactDir, "cross-server-summary.json");
        try
        {
            await crossServerReporter.GenerateAsync(results, summaryPath);
            Console.WriteLine($"✓ Cross-server summary: {summaryPath}");
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"⚠ Failed to generate cross-server summary: {ex.Message}");
        }

        if (results.Any(r => r.Status == "error"))
            return ExitCodes.Error;
        if (results.Any(r => r.Summary?.Failed > 0))
            return ExitCodes.TestFailed;
        return ExitCodes.Success;
    }

    private async Task<int> ExecuteAllProjectsAsync(ConfigManager configManager, string modules,
        string suiteId, string testCaseIds, long environmentId, bool wait, int timeout, string callbackUrl,
        bool headless, bool ciMode, string serverRef, string projectsFilter = null)
    {
        var serverManager = new ServerManager(configManager);
        var server = serverManager.ResolveServer(serverRef);
        var config = configManager.CurrentConfig;

        var apiKey = serverManager.ResolveApiKey(server);
        var resolvedUrl = config.ResolveEnvVars(server.Url);
        var effectiveTimeout = timeout > 0 ? timeout : config.Run.Timeout;
        var client = ApiClient.Create(resolvedUrl, apiKey, effectiveTimeout);

        var projectsResponse = await client.GetProjectsAsync();
        if (projectsResponse.Tag != 1 || projectsResponse.Data == null || !projectsResponse.Data.Any())
            throw new InvalidOperationException("No projects found on the server.");

        var allProjects = projectsResponse.Data;
        
        var targetProjects = new List<CliProjectModel>();
        if (!string.IsNullOrEmpty(projectsFilter))
        {
            var cleanedFilter = projectsFilter.Trim().Trim('"', '\'');
            var filterNames = cleanedFilter.Split(',', StringSplitOptions.RemoveEmptyEntries)
                .Select(n => n.Trim().Trim('"', '\''))
                .ToList();
            
            foreach (var filter in filterNames)
            {
                CliProjectModel matched = null;
                
                if (long.TryParse(filter, out var projectId))
                {
                    matched = allProjects.FirstOrDefault(p => p.Id == projectId);
                }
                else
                {
                    matched = allProjects.FirstOrDefault(p => 
                        p.Name.Equals(filter, StringComparison.OrdinalIgnoreCase));
                }
                
                if (matched != null)
                {
                    targetProjects.Add(matched);
                }
                else
                {
                    Console.Error.WriteLine($"⚠ Project '{filter}' not found. Available projects:");
                    foreach (var p in allProjects)
                    {
                        Console.Error.WriteLine($"  • {p.Name} (ID: {p.Id})");
                    }
                }
            }
            
            if (!targetProjects.Any())
                throw new InvalidOperationException($"No matching projects found for: {projectsFilter}");
        }
        else
        {
            targetProjects = allProjects.ToList();
        }

        Console.WriteLine($"Executing on {targetProjects.Count} project(s):");
        foreach (var p in targetProjects)
        {
            Console.WriteLine($"  • {p.Name} (ID: {p.Id})");
        }
        Console.WriteLine();

        var results = new List<ProjectRunResult>();

        foreach (var project in targetProjects)
        {
            var runResult = new ProjectRunResult
            {
                ProjectId = project.Id,
                ProjectName = project.Name,
                Status = "error"
            };

            _lastServerSummary = null;

            try
            {
                Console.WriteLine();
                Console.WriteLine($"════════════════════════════════════════════════════════════════");
                Console.WriteLine($"  项目: {project.Name} (ID: {project.Id})");
                Console.WriteLine($"  服务器: {server.Name}");
                Console.WriteLine($"════════════════════════════════════════════════════════════════");

                var exitCode = await ExecuteForServerAsync(server, serverManager, client, config,
                    project.Id, modules, suiteId, testCaseIds, environmentId, true, timeout, callbackUrl,
                    headless, ciMode, project.Name, project.Name);

                runResult.Status = (exitCode == ExitCodes.Success || exitCode == ExitCodes.TestFailed) ? "completed" : "error";
                runResult.BatchRunId = _lastBatchRunId;
                runResult.Summary = _lastServerSummary;
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine($"✗ Project '{project.Name}' failed: {ex.Message}");
                runResult.Error = ex.Message;
            }

            results.Add(runResult);
        }

        var artifactDir = config.Reporting.ArtifactDir;
        if (!Directory.Exists(artifactDir))
            Directory.CreateDirectory(artifactDir);

        Console.WriteLine();
        Console.WriteLine($"════════════════════════════════════════════════════════════════");
        Console.WriteLine($"                    📊 多项目执行汇总");
        Console.WriteLine($"════════════════════════════════════════════════════════════════");
        Console.WriteLine();
        Console.WriteLine($"  {"项目名称",-25} {"状态",-10} {"运行ID"}");
        Console.WriteLine($"  {"─────────────────────────",-25} {"──────────",-10} {"──────────"}");

        var totalFailed = 0;
        var totalPassed = 0;
        var totalTests = 0;

        foreach (var result in results)
        {
            var statusIcon = result.Status switch
            {
                "completed" => "✅",
                "failed" => "❌",
                _ => "⚠️"
            };
            Console.WriteLine($"  {result.ProjectName,-25} {statusIcon} {result.Status,-6} {result.BatchRunId}");
            
            if (result.Summary != null)
            {
                totalTests += result.Summary.TotalTests;
                totalPassed += result.Summary.Passed;
                totalFailed += result.Summary.Failed;

                if (!string.IsNullOrEmpty(result.Summary.WebUrl))
                {
                    Console.WriteLine($"              View: {result.Summary.WebUrl}");
                }

                if (result.Summary.FailedCases?.Any() == true)
                {
                    Console.WriteLine();
                    Console.WriteLine($"              ❌ Failed cases ({result.Summary.FailedCases.Count}):");
                    int caseIndex = 1;
                    foreach (var failedCase in result.Summary.FailedCases)
                    {
                        Console.WriteLine($"                [{caseIndex}] {failedCase.TestName}");
                        Console.WriteLine($"                    Module: {failedCase.Module ?? "N/A"}");
                        Console.WriteLine($"                    Status: {failedCase.RunResult}");
                        if (!string.IsNullOrEmpty(failedCase.IssueSummary))
                        {
                            Console.WriteLine($"                    Error: {failedCase.IssueSummary}");
                        }
                        if (!string.IsNullOrEmpty(failedCase.DetailUrl))
                        {
                            Console.WriteLine($"                    Detail: {failedCase.DetailUrl}");
                        }
                        caseIndex++;
                    }
                    Console.WriteLine();
                }
            }
        }

        Console.WriteLine();
        Console.WriteLine($"  总计: {results.Count} 个项目, {totalTests} 个测试用例");
        Console.WriteLine($"  通过: {totalPassed}, 失败: {totalFailed}");
        Console.WriteLine($"════════════════════════════════════════════════════════════════");

        foreach (var result in results)
        {
            if (!string.IsNullOrEmpty(result.BatchRunId))
            {
                try
                {
                    await ExportResults(client, result.BatchRunId, config, result.ProjectName, server);
                }
                catch (Exception ex)
                {
                    Console.Error.WriteLine($"⚠ Failed to export report for '{result.ProjectName}': {ex.Message}");
                }
            }
        }

        var summaryPath = Path.Combine(artifactDir, "cross-server-summary.json");
        try
        {
            await GenerateSummaryReport(results, server, summaryPath);
            Console.WriteLine($"✓ Summary report: {summaryPath}");
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"⚠ Failed to generate summary report: {ex.Message}");
        }

        if (results.Any(r => r.Status == "error"))
            return ExitCodes.Error;
        if (results.Any(r => r.Summary?.Failed > 0))
            return ExitCodes.TestFailed;
        return ExitCodes.Success;
    }

    private string _lastBatchRunId;
    private ServerTestSummary _lastServerSummary;

    private async Task GenerateSummaryReport(List<ProjectRunResult> results, ServerEntry server, string outputPath)
    {
        var serverResults = results.Select(r => new ServerRunResult
        {
            ServerId = server.Id,
            ServerName = server.Name,
            ServerUrl = server.Url,
            Status = r.Status,
            BatchRunId = r.BatchRunId,
            ProjectId = r.ProjectId,
            ProjectName = r.ProjectName,
            Summary = r.Summary,
            Error = r.Error
        }).ToList();

        var report = new CrossServerReport
        {
            GeneratedAt = DateTime.UtcNow,
            TotalServers = 1,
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

        var options = new System.Text.Json.JsonSerializerOptions
        {
            WriteIndented = true,
            PropertyNamingPolicy = System.Text.Json.JsonNamingPolicy.CamelCase
        };

        var json = System.Text.Json.JsonSerializer.Serialize(report, options);
        await File.WriteAllTextAsync(outputPath, json);
    }

    private async Task<int> ExecuteForServerAsync(ServerEntry server, ServerManager serverManager, ApiClient client,
        McpTestConfig config, long projectId, string modules, string suiteId, string testCaseIds,
        long environmentId, bool wait, int timeout, string callbackUrl, bool headless, bool ciMode,
        string projectName, string serverSubDir = null)
    {
        long effectiveProjectId = await ResolveProjectId(projectId, projectName, serverManager, server, client);

        var projectEntry = serverManager.ResolveProject(server, projectName);
        var effectiveEnvironmentId = environmentId > 0 ? environmentId
            : (!string.IsNullOrEmpty(projectEntry?.Environment) && long.TryParse(projectEntry.Environment, out var pe) ? pe
            : (!string.IsNullOrEmpty(config.Environment) && long.TryParse(config.Environment, out var ce) ? ce : 0));
        var effectiveTimeout = timeout > 0 ? timeout : config.Run.Timeout;
        var effectiveHeadless = headless || config.Run.Headless || ciMode;

        var ciContext = CiDetector.Detect();
        if (!wait && !ciContext.IsCI)
        {
            wait = true;
        }

        var request = new CliTriggerRunRequest
        {
            ProjectId = effectiveProjectId,
            Modules = modules ?? string.Join(",", config.Run.Modules),
            SuiteId = string.IsNullOrEmpty(suiteId) ? null : long.Parse(suiteId),
            TestCaseIds = testCaseIds ?? config.Run.TestCases,
            EnvironmentId = effectiveEnvironmentId,
            CallbackUrl = callbackUrl ?? config.Run.CallbackUrl,
            Headless = effectiveHeadless,
            CiContext = new CiRunContext
            {
                CommitSha = ciContext.CommitSha,
                Branch = ciContext.Branch,
                BuildNumber = ciContext.BuildNumber,
                PipelineName = ciContext.PipelineName,
                Platform = ciContext.Platform?.ToString()
            }
        };

        Console.WriteLine("Triggering batch test run...");
        var response = await client.TriggerRunAsync(request);

        if (response.Tag != 1)
        {
            Console.Error.WriteLine($"Error: {response.Message}");
            return ExitCodes.Error;
        }

        var result = response.Data;
        _lastBatchRunId = result.BatchRunId;
        Console.WriteLine();
        Console.WriteLine($"✓ Batch run triggered successfully.");
        Console.WriteLine($"  Batch Run ID: {result.BatchRunId}");
        Console.WriteLine($"  Total cases: {result.TotalCases}");
        Console.WriteLine($"  Queued cases: {result.QueuedCases}");
        Console.WriteLine($"  Rejected cases: {result.RejectedCases}");

        if (result.RejectedDetails?.Any() == true)
        {
            Console.WriteLine();
            Console.WriteLine($"  Rejected cases: {result.RejectedDetails.Count}");
        }

        if (!wait)
        {
            return ExitCodes.Success;
        }
        var completionResult = await WaitForCompletion(client, result.BatchRunId, effectiveTimeout, config, serverSubDir, server);

        _lastServerSummary = new ServerTestSummary
        {
            TotalTests = completionResult.TotalCount,
            Passed = completionResult.PassedCount,
            Failed = completionResult.FailedCount,
            PassRate = completionResult.TotalCount > 0
                ? Math.Round((double)completionResult.PassedCount / completionResult.TotalCount * 100, 2)
                : 0,
            WebUrl = completionResult.WebUrl,
            FailedCases = completionResult.FailedCases
        };

        if (ciMode && config.CI.BlockPipeline && completionResult.FailedCount > config.CI.FailThreshold)
        {
            Console.WriteLine();
            Console.WriteLine($"✗ Pipeline blocked: {completionResult.FailedCount} failures exceed threshold of {config.CI.FailThreshold}");
            return ExitCodes.TestFailed;
        }

        return ExitCodes.Success;
    }

    private async Task<CompletionResult> WaitForCompletion(ApiClient client, string batchRunId, int timeout, McpTestConfig config, string serverSubDir = null, ServerEntry server = null)
    {
        var startTime = DateTime.Now;
        var pollInterval = config.Run.PollInterval * 1000;
        var result = new CompletionResult();
        var lastOutputTime = DateTime.Now;
        var outputInterval = TimeSpan.FromMinutes(1);
        
        while ((DateTime.Now - startTime).TotalSeconds < timeout)
        {
            var status = await client.GetBatchStatusAsync(batchRunId);
            var d = status.Data;
            
            if (d == null)
            {
                await Task.Delay(pollInterval);
                continue;
            }

            result.TotalCount = d.TotalCases;
            result.PassedCount = d.PassedCases;
            result.FailedCount = d.FailedCases;

            var now = DateTime.Now;
            if (d.Status == "Finished" || d.Status == "Cancelled" || (now - lastOutputTime) >= outputInterval)
            {
                var pct = d.TotalCases > 0 ? (int)((double)d.FinishedCases / d.TotalCases * 100) : 0;
                var filled = Math.Max(0, Math.Min(20, pct / 5));
                var empty = 20 - filled;
                var bar = new string('█', filled) + new string('░', empty);
                
                Console.WriteLine($"  [{d.ElapsedSeconds}s] [{bar}] {d.FinishedCases}/{d.TotalCases} ({pct}%) {d.Status}...");
                lastOutputTime = now;
            }

            if (d.Status == "Finished" || d.Status == "Cancelled")
            {
                Console.WriteLine();
                Console.WriteLine("════════════════════════════════════════════════════════════════");
                Console.WriteLine("                      BATCH RUN SUMMARY");
                Console.WriteLine("════════════════════════════════════════════════════════════════");
                Console.WriteLine();
                
                var passRate = d.TotalCases > 0 ? (int)((double)d.PassedCases / d.TotalCases * 100) : 0;
                Console.WriteLine($"  Total: {d.TotalCases}");
                Console.WriteLine($"  Passed: {d.PassedCases} ({passRate}%)");
                Console.WriteLine($"  Failed: {d.FailedCases}");
                Console.WriteLine($"  Cancelled: {d.CancelledCases}");
                Console.WriteLine($"  Duration: {d.ElapsedSeconds}s");
                
                Console.WriteLine();
                Console.WriteLine("  Status: " + (d.FailedCases == 0 ? "✅ ALL PASSED" : "❌ Some failed"));
                
                if (!string.IsNullOrEmpty(d.WebUrl))
                {
                    var frontendUrl = ResolveFrontendUrl(d.WebUrl, null, config, server);
                    Console.WriteLine();
                    Console.WriteLine($"  View results: {frontendUrl}");
                    result.WebUrl = frontendUrl;
                }
                
                if (d.Modules?.Any() == true)
                {
                    Console.WriteLine();
                    Console.WriteLine("  Module breakdown:");
                    foreach (var m in d.Modules)
                    {
                        var mPct = m.Total > 0 ? (int)((double)(m.Passed + m.Failed) / m.Total * 100) : 0;
                        var mFilled = Math.Max(0, Math.Min(20, mPct / 5));
                        var mEmpty = 20 - mFilled;
                        Console.WriteLine($"    {m.Module,-20} {new string('█', mFilled)}{new string('░', mEmpty)} {m.Passed + m.Failed}/{m.Total} ({mPct}%)");
                    }
                }

                if (d.FailedCases > 0)
                {
                    result.FailedCases = await GetFailedCases(client, batchRunId, config, server);
                    await PrintFailedCases(client, batchRunId, config, server);
                }
                else
                {
                    Console.WriteLine();
                    Console.WriteLine("════════════════════════════════════════════════════════════════");
                    Console.WriteLine("                    ✅ ALL TESTS PASSED!");
                    Console.WriteLine("════════════════════════════════════════════════════════════════");
                }

                try
                {
                    await ExportResults(client, batchRunId, config, serverSubDir, server);
                }
                catch (Exception ex)
                {
                    Console.Error.WriteLine($"⚠ Failed to export report: {ex.Message}");
                }
                break;
            }

            await Task.Delay(pollInterval);
        }

        return result;
    }

    private async Task ExportResults(ApiClient client, string batchRunId, McpTestConfig config, string serverSubDir = null, ServerEntry server = null)
    {
        var artifactDir = config.Reporting.ArtifactDir;
        if (!string.IsNullOrEmpty(serverSubDir))
        {
            artifactDir = Path.Combine(artifactDir, serverSubDir);
        }
        if (!Directory.Exists(artifactDir))
        {
            Directory.CreateDirectory(artifactDir);
        }

        var resultsResponse = await client.GetBatchResultsAsync(batchRunId);
        if (resultsResponse.Tag != 1 || resultsResponse.Data == null)
        {
            return;
        }

        var tokenStore = new MultiServerCredentialStore();
        var loginToken = tokenStore.Load(server?.Id ?? "default-server");

        foreach (var caseResult in resultsResponse.Data.Cases)
        {
            caseResult.Token = loginToken;
        }

        foreach (var format in config.Reporting.Formats)
        {
            var outputPath = Path.Combine(artifactDir, $"test-report-{batchRunId}.{(format == "junit" ? "xml" : format == "html" ? "html" : "json")}");
            
            switch (format.ToLowerInvariant())
            {
                case "junit":
                    var junitReporter = new JUnitReporter();
                    await junitReporter.GenerateAsync(resultsResponse.Data, outputPath);
                    Console.WriteLine($"  ✓ JUnit report: {outputPath}");
                    break;
                case "summary":
                    var summaryReporter = new SummaryReporter();
                    await summaryReporter.GenerateAsync(resultsResponse.Data, outputPath);
                    Console.WriteLine($"  ✓ Summary report: {outputPath}");
                    break;
                case "html":
                    var htmlReporter = new HtmlReporter();
                    await htmlReporter.GenerateAsync(resultsResponse.Data, outputPath);
                    Console.WriteLine($"  ✓ HTML report: {outputPath}");
                    break;
            }
        }
    }

    private async Task<List<FailedTestCase>> GetFailedCases(ApiClient client, string batchRunId, McpTestConfig config, ServerEntry server = null)
    {
        var resultsResponse = await client.GetBatchResultsAsync(batchRunId);
        if (resultsResponse.Tag != 1 || resultsResponse.Data == null)
            return new List<FailedTestCase>();

        var failedCases = resultsResponse.Data.Cases
            .Where(t => t.RunResult == "Failure" || t.RunResult == "Cancelled")
            .ToList();

        if (!failedCases.Any())
            return new List<FailedTestCase>();

        var baseUrl = ResolveFrontendBaseUrl(resultsResponse.Data.WebUrl, null, config, server);
        
        var tokenStore = new MultiServerCredentialStore();
        var loginToken = tokenStore.Load(server?.Id ?? "default-server");

        var result = new List<FailedTestCase>();
        foreach (var testCase in failedCases)
        {
            var caseDetailUrl = BuildCaseDetailUrl(testCase, resultsResponse.Data.WebUrl, config, server, loginToken);

            long.TryParse(testCase.TestCaseId, out var tcId);
            result.Add(new FailedTestCase
            {
                TestCaseId = tcId,
                TestId = testCase.TestId,
                TestName = testCase.TestName,
                Module = testCase.Module,
                RunResult = testCase.RunResult,
                DurationSeconds = testCase.DurationSeconds,
                IssueSummary = testCase.IssueSummary,
                SuiteId = testCase.SuiteId,
                DetailUrl = caseDetailUrl
            });
        }

        return result;
    }

    private async Task PrintFailedCases(ApiClient client, string batchRunId, McpTestConfig config, ServerEntry server = null)
    {
        var resultsResponse = await client.GetBatchResultsAsync(batchRunId);
        if (resultsResponse.Tag != 1 || resultsResponse.Data == null)
            return;

        var failedCases = resultsResponse.Data.Cases
            .Where(t => t.RunResult == "Failure" || t.RunResult == "Cancelled")
            .ToList();

        if (!failedCases.Any())
            return;

        var baseUrl = ResolveFrontendBaseUrl(resultsResponse.Data.WebUrl, null, config, server);
        var detailUrl = $"{baseUrl}/BatchRun/Detail/{batchRunId}";
        
        var tokenStore = new MultiServerCredentialStore();
        var loginToken = tokenStore.Load(server?.Id ?? "default-server");

        Console.WriteLine();
        Console.WriteLine("════════════════════════════════════════════════════════════════");
        Console.WriteLine("                    ❌ FAILED TEST CASES");
        Console.WriteLine("════════════════════════════════════════════════════════════════");
        Console.WriteLine($"  Batch Run ID: {batchRunId}");
        Console.WriteLine($"  Details URL: {detailUrl}");
        Console.WriteLine("════════════════════════════════════════════════════════════════");

        int index = 1;
        foreach (var testCase in failedCases)
        {
            Console.WriteLine();
            Console.WriteLine($"  [{index}] {testCase.TestName}");
            var displayTestId = !string.IsNullOrEmpty(testCase.TestId) && !IsNumeric(testCase.TestId) 
                    ? testCase.TestId 
                    : (testCase.TestCaseId ?? "N/A");
                Console.WriteLine($"      TestId: {displayTestId}");
            Console.WriteLine($"      TestName: {testCase.TestName ?? "N/A"}");
            Console.WriteLine($"      Module: {testCase.Module ?? "N/A"}");
            Console.WriteLine($"      Status: {testCase.RunResult}");
            Console.WriteLine($"      Duration: {testCase.DurationSeconds}s");
            
            if (!string.IsNullOrEmpty(testCase.IssueSummary))
            {
                Console.WriteLine($"      Error: {testCase.IssueSummary}");
            }
            
            var caseDetailUrl = BuildCaseDetailUrl(testCase, resultsResponse.Data.WebUrl, config, server, loginToken);
            
            if (!string.IsNullOrEmpty(caseDetailUrl))
            {
                Console.WriteLine($"      View Details: {caseDetailUrl}");
                Console.WriteLine($"      Open (new tab): mcp-test open {caseDetailUrl} --new-tab");
            }
            
            index++;
        }

        Console.WriteLine();
        Console.WriteLine($"  Total: {failedCases.Count} failed case(s)");
        Console.WriteLine("════════════════════════════════════════════════════════════════");
        
        Console.WriteLine();
        Console.WriteLine("════════════════════════════════════════════════════════════════");
        Console.WriteLine("                    📋 TEST CASE SUMMARY");
        Console.WriteLine("════════════════════════════════════════════════════════════════");
        Console.WriteLine();
        
        var summaryByModule = failedCases.GroupBy(c => c.Module ?? "Uncategorized")
            .Select(g => new { Module = g.Key, Count = g.Count() })
            .OrderByDescending(g => g.Count);
        
        Console.WriteLine("  Failure Distribution by Module:");
        foreach (var group in summaryByModule)
        {
            Console.WriteLine($"  ├─ {group.Module}: {group.Count} failure(s)");
        }
        
        Console.WriteLine();
        Console.WriteLine("  Common Failure Reasons:");
        var errorCategories = failedCases
            .Where(c => !string.IsNullOrEmpty(c.IssueSummary))
            .Select(c => 
            {
                if (c.IssueSummary.Contains("timeout", StringComparison.OrdinalIgnoreCase)) return "Timeout";
                if (c.IssueSummary.Contains("error", StringComparison.OrdinalIgnoreCase)) return "Error";
                if (c.IssueSummary.Contains("fail", StringComparison.OrdinalIgnoreCase)) return "Assertion Failure";
                return "Other";
            })
            .GroupBy(c => c)
            .Select(g => new { Category = g.Key, Count = g.Count() })
            .OrderByDescending(g => g.Count);
        
        foreach (var category in errorCategories)
        {
            Console.WriteLine($"  ├─ {category.Category}: {category.Count}");
        }
        
        Console.WriteLine();
        Console.WriteLine("  Quick Actions:");
        Console.WriteLine($"  ├─ Generate HTML report: mcp-test report {batchRunId} --format html");
        Console.WriteLine($"  ├─ Open batch run: mcp-test open {detailUrl} --new-tab");
        Console.WriteLine($"  └─ Export results: mcp-test results {batchRunId}");
        Console.WriteLine("════════════════════════════════════════════════════════════════");

        Console.WriteLine();
        Console.WriteLine("════════════════════════════════════════════════════════════════");
        Console.WriteLine("                    🔧 TROUBLESHOOTING GUIDE");
        Console.WriteLine("════════════════════════════════════════════════════════════════");
        Console.WriteLine();
        Console.WriteLine("  To investigate failures:");
        Console.WriteLine("  ├─ View detailed report: mcp-test report " + batchRunId + " --format summary");
        Console.WriteLine("  ├─ Open batch run in browser: mcp-test open " + detailUrl);
        Console.WriteLine("  ├─ Get full results: mcp-test results " + batchRunId);
        Console.WriteLine("  └─ Check status: mcp-test status " + batchRunId);
        Console.WriteLine();
        Console.WriteLine("  Common issues and fixes:");
        Console.WriteLine("  • Timeout errors: Increase --timeout value");
        Console.WriteLine("  • Authentication issues: Re-run 'mcp-test auth login'");
        Console.WriteLine("  • Network errors: Check server connectivity");
        Console.WriteLine("  • Test failures: Review test case definitions in the portal");
        Console.WriteLine("════════════════════════════════════════════════════════════════");
    }

    private async Task<long> ResolveProjectId(long projectId, string projectName, ServerManager serverManager, ServerEntry server, ApiClient client)
    {
        if (projectId > 0)
            return projectId;

        var projectEntry = serverManager.ResolveProject(server, projectName);
        var resolvedProjectName = projectName ?? projectEntry?.Name ?? serverManager.Config.Current?.Project;
        var resolvedProjectId = projectEntry?.Id;

        if (!string.IsNullOrEmpty(resolvedProjectName))
        {
            var projectsResponse = await client.GetProjectsAsync();
            if (projectsResponse.Tag == 1 && projectsResponse.Data != null)
            {
                var project = projectsResponse.Data.FirstOrDefault(p =>
                    p.Name.Equals(resolvedProjectName, StringComparison.OrdinalIgnoreCase));
                if (project != null)
                {
                    Console.WriteLine($"✓ Resolved project name '{resolvedProjectName}' to ID: {project.Id}");
                    return project.Id;
                }

                Console.Error.WriteLine($"✗ Project '{resolvedProjectName}' not found. Available projects:");
                foreach (var p in projectsResponse.Data)
                {
                    Console.Error.WriteLine($"  - {p.Name} (ID: {p.Id})");
                }
                throw new InvalidOperationException($"Project '{resolvedProjectName}' not found");
            }
        }

        if (!string.IsNullOrEmpty(resolvedProjectId) && long.TryParse(resolvedProjectId, out var pid))
            return pid;

        throw new InvalidOperationException("Project not specified. Use --project <id/name> or set default project in config.");
    }

    private class CompletionResult
    {
        public int TotalCount { get; set; }
        public int PassedCount { get; set; }
        public int FailedCount { get; set; }
        public string WebUrl { get; set; }
        public List<FailedTestCase> FailedCases { get; set; } = new();
    }

    private bool IsNumeric(string value)
    {
        return long.TryParse(value, out _);
    }

    private string ResolveFrontendBaseUrl(string webUrl, string frontendBaseUrl, McpTestConfig config, ServerEntry server = null)
    {
        if (!string.IsNullOrEmpty(frontendBaseUrl))
            return frontendBaseUrl;

        if (server != null && !string.IsNullOrEmpty(server.FrontendUrl))
            return server.FrontendUrl;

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
            var apiUri = new Uri(config.Server);
            var port = apiUri.Port == 8081 ? 85 : apiUri.Port;
            return $"{apiUri.Scheme}://{apiUri.Host}:{port}";
        }
        catch
        {
            return config.Server;
        }
    }

    private string ResolveFrontendUrl(string webUrl, string frontendBaseUrl, McpTestConfig config, ServerEntry server = null)
    {
        if (string.IsNullOrEmpty(webUrl))
            return ResolveFrontendBaseUrl(null, frontendBaseUrl, config, server);

        try
        {
            var uri = new Uri(webUrl);
            var baseUrl = ResolveFrontendBaseUrl(webUrl, frontendBaseUrl, config, server);
            return $"{baseUrl.TrimEnd('/')}{uri.PathAndQuery}";
        }
        catch
        {
            return ResolveFrontendBaseUrl(null, frontendBaseUrl, config, server);
        }
    }

    private string BuildCaseDetailUrl(CaseResult testCase, string batchWebUrl, McpTestConfig config, ServerEntry server, string loginToken)
    {
        if (!string.IsNullOrEmpty(testCase.WebUrl))
        {
            try
            {
                var uri = new Uri(testCase.WebUrl);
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

                if (!string.IsNullOrEmpty(loginToken))
                {
                    queryParams.Add($"token={Uri.EscapeDataString(loginToken)}");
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
            }
        }

        var fallbackBaseUrl = ResolveFrontendBaseUrl(batchWebUrl, null, config, server);
        if (!string.IsNullOrEmpty(testCase.TestCaseId))
        {
            var url = $"{fallbackBaseUrl}/suite/Detail/{testCase.TestCaseId}";
            var queryParams = new List<string>();
            if (!string.IsNullOrEmpty(testCase.SuiteId))
            {
                queryParams.Add($"suiteId={testCase.SuiteId}");
            }
            if (!string.IsNullOrEmpty(loginToken))
            {
                queryParams.Add($"token={Uri.EscapeDataString(loginToken)}");
            }
            if (queryParams.Any())
            {
                url += "?" + string.Join("&", queryParams);
            }
            return url;
        }

        return string.Empty;
    }
    
    private string CleanApiKey(string apiKey)
    {
        if (string.IsNullOrEmpty(apiKey))
            return apiKey;
        
        // 移除非ASCII字符和控制字符
        return new string(apiKey.Where(c => c <= 127 && !char.IsControl(c)).ToArray()).Trim();
    }
    
    private bool IsValidAsciiToken(string token)
        {
            if (string.IsNullOrEmpty(token))
                return false;
            
            // 检查是否包含非ASCII字符
            foreach (char c in token)
            {
                if (c > 127)
                    return false;
            }
            
            // 检查是否包含常见的错误字符（如✗、✓等）
            if (token.Contains("✗") || token.Contains("✓") || token.Contains("Login") || token.Contains("Token"))
                return false;
            
            return true;
        }

        private class ProjectRunResult
        {
            public long ProjectId { get; set; }
            public string ProjectName { get; set; }
            public string Status { get; set; }
            public string BatchRunId { get; set; }
            public ServerTestSummary Summary { get; set; }
            public string Error { get; set; }
        }
    }
