using McpTest.Cli.Infrastructure;
using McpTest.Cli.Models;

namespace McpTest.Cli.Commands;

public class DemoCommand
{
    private readonly DemoApiClient _demoApi;
    private readonly Reporters.JUnitReporter _junitReporter;
    private string _currentBatchRunId = "BR-20260511-DEMO01";

    public DemoCommand()
    {
        _demoApi = new DemoApiClient();
        _junitReporter = new Reporters.JUnitReporter();
    }

    public async Task<int> ExecuteAsync(string scenario)
    {
        PrintBanner();

        switch (scenario?.ToLowerInvariant())
        {
            case "auth": return await DemoAuthAsync();
            case "projects": return await DemoProjectsAsync();
            case "modules": return await DemoModulesAsync();
            case "run": return await DemoRunAsync();
            case "status": return await DemoStatusAsync();
            case "results": return await DemoResultsAsync();
            case "report": return await DemoReportAsync();
            case "cancel": return await DemoCancelAsync();
            case "full":
            default: return await DemoFullWorkflowAsync();
        }
    }

    private async Task<int> DemoFullWorkflowAsync()
    {
        PrintStep("1/7", "AUTH", "Simulating authentication...");
        await DemoAuthAsync();

        PrintStep("2/7", "PROJECTS", "Listing available projects...");
        await DemoProjectsAsync();

        PrintStep("3/7", "MODULES", "Listing modules for project...");
        await DemoModulesAsync();

        PrintStep("4/7", "RUN", "Triggering batch test run...");
        await DemoRunAsync();

        PrintStep("5/7", "STATUS", "Checking run progress...");
        await DemoStatusAsync();

        PrintStep("6/7", "RESULTS", "Fetching detailed results...");
        await DemoResultsAsync();

        PrintStep("7/7", "REPORT", "Generating JUnit report...");
        await DemoReportAsync();

        PrintSummary();
        return ExitCodes.Success;
    }

    private async Task<int> DemoAuthAsync()
    {
        PrintCommand("mcp-test auth login https://demo.mcp-test.io demo-api-key-20260511");
        Console.WriteLine("  Authenticating...");
        await Task.Delay(500);
        Console.WriteLine("  Authenticated successfully.");
        Console.WriteLine("    Server: https://demo.mcp-test.io");
        Console.WriteLine("    Credentials saved to ~/.mcp-test/credentials");

        Console.WriteLine();
        PrintCommand("mcp-test auth status");
        Console.WriteLine("  Server: https://demo.mcp-test.io");
        Console.WriteLine("  API Key: demo-api-2***");
        return ExitCodes.Success;
    }

    private async Task<int> DemoProjectsAsync()
    {
        PrintCommand("mcp-test projects list");
        var response = await _demoApi.GetProjectsAsync();
        Console.WriteLine($"  {"ID",-22} {"Name",-22} {"Description"}");
        Console.WriteLine("  " + new string('─', 66));
        foreach (var p in response.Data)
            Console.WriteLine($"  {p.Id,-22} {p.Name,-22} {p.Description}");
        return ExitCodes.Success;
    }

    private async Task<int> DemoModulesAsync()
    {
        PrintCommand("mcp-test modules list --project 1");
        var response = await _demoApi.GetModulesAsync("1");
        Console.WriteLine($"  {"Module",-22} {"Locked Cases",-14} {"Total Cases"}");
        Console.WriteLine("  " + new string('─', 52));
        foreach (var m in response.Data)
        {
            var warning = m.LockedCaseCount == 0 ? " ⚠" : "";
            Console.WriteLine($"  {m.Module,-22} {m.LockedCaseCount,-14}{warning} {m.TotalCaseCount}");
        }
        return ExitCodes.Success;
    }

    private async Task<int> DemoRunAsync()
    {
        PrintCommand("mcp-test run --project 1 --modules UserAuth,ProductCatalog,ShoppingCart --wait");
        var triggerResponse = await _demoApi.TriggerRunAsync(new CliTriggerRunRequest { ProjectId = 1 });
        _currentBatchRunId = triggerResponse.Data.BatchRunId;

        Console.WriteLine("  Batch run triggered successfully.");
        Console.WriteLine($"    Batch Run ID: {_currentBatchRunId}");
        Console.WriteLine($"    Total cases: {triggerResponse.Data.TotalCases} (queued: {triggerResponse.Data.QueuedCases}, rejected: {triggerResponse.Data.RejectedCases})");

        if (triggerResponse.Data.RejectedDetails?.Any() == true)
        {
            Console.WriteLine("    Rejected:");
            foreach (var r in triggerResponse.Data.RejectedDetails)
                Console.WriteLine($"      {r.TestName ?? r.TestCaseId} ({r.Reason})");
        }

        Console.WriteLine();
        Console.WriteLine("  Waiting for batch run to complete (timeout: 600s)...");
        _demoApi.ResetPollingState();

        for (var i = 0; i < 5; i++)
        {
            var status = await _demoApi.GetBatchStatusAsync(_currentBatchRunId);
            var d = status.Data;
            var pct = d.TotalCases > 0 ? (int)((double)d.FinishedCases / d.TotalCases * 100) : 0;
            var bar = new string('█', pct / 5) + new string('░', 20 - pct / 5);
            Console.WriteLine($"  [{d.ElapsedSeconds}s] [{bar}] {d.FinishedCases}/{d.TotalCases} ({pct}%) {d.Status}... {d.PassedCases} passed, {d.FailedCases} failed");
            if (d.Status == "Finished" || d.Status == "Cancelled") break;
            await Task.Delay(800);
        }

        Console.WriteLine();
        Console.WriteLine("  Batch run completed: 44 passed, 6 failed (51 total)");
        return ExitCodes.Success;
    }

    private async Task<int> DemoStatusAsync()
    {
        PrintCommand($"mcp-test status {_currentBatchRunId}");

        _demoApi.ResetPollingState();
        for (var i = 0; i < 5; i++) await _demoApi.GetBatchStatusAsync(_currentBatchRunId);

        var finalStatus = await _demoApi.GetBatchStatusAsync(_currentBatchRunId);
        var d = finalStatus.Data;
        var pct = d.TotalCases > 0 ? (int)((double)d.FinishedCases / d.TotalCases * 100) : 0;

        Console.WriteLine($"  Batch Run: {_currentBatchRunId}");
        Console.WriteLine($"  Status: {d.Status}");
        Console.WriteLine($"  Progress: {new string('█', pct / 5)}{new string('░', 20 - pct / 5)} {d.FinishedCases}/{d.TotalCases} ({pct}%)");
        Console.WriteLine();

        if (d.Modules?.Any() == true)
        {
            Console.WriteLine("  Module Breakdown:");
            foreach (var m in d.Modules)
            {
                var mPct = m.Total > 0 ? (int)((double)(m.Passed + m.Failed) / m.Total * 100) : 0;
                var filled = Math.Max(0, Math.Min(20, mPct / 5));
                var empty = 20 - filled;
                Console.WriteLine($"    {m.Module,-20} {new string('█', filled)}{new string('░', empty)} {m.Passed + m.Failed}/{m.Total} ({mPct}%)  {m.Passed} passed, {m.Failed} failed{(m.Pending > 0 ? $", {m.Pending} pending" : "")}");
            }
        }

        Console.WriteLine();
        Console.WriteLine($"  Elapsed: {d.ElapsedSeconds}s");
        return ExitCodes.Success;
    }

    private async Task<int> DemoResultsAsync()
    {
        PrintCommand($"mcp-test results {_currentBatchRunId}");

        var response = await _demoApi.GetBatchResultsAsync(_currentBatchRunId);
        var data = response.Data;

        Console.WriteLine($"  {"Test Case",-36} {"Module",-12} {"Result",-8} {"Duration",-10} {"Issue"}");
        Console.WriteLine("  " + new string('─', 100));

        foreach (var c in data.Cases)
        {
            var resultIcon = c.RunResult == "Success" ? "✓ PASS" : c.RunResult == "Failure" ? "✗ FAIL" : c.RunResult;
            var issue = c.RunResult == "Failure" ? c.IssueSummary ?? "" : "";
            var truncatedIssue = issue.Length > 50 ? issue[..47] + "..." : issue;
            Console.WriteLine($"  {c.TestName,-36} {c.Module,-12} {resultIcon,-8} {c.DurationSeconds + "s",-10} {truncatedIssue}");
        }

        Console.WriteLine();
        Console.WriteLine($"  Summary: {data.Summary.Passed} passed, {data.Summary.Failed} failed ({data.Summary.Total} total)");
        return data.Summary.Failed > 0 ? ExitCodes.TestFailure : ExitCodes.Success;
    }

    private async Task<int> DemoReportAsync()
    {
        var outputPath = Path.Combine(Path.GetTempPath(), $"mcp-test-demo-report-{DateTime.Now:yyyyMMdd-HHmmss}.xml");

        PrintCommand($"mcp-test report {_currentBatchRunId} --format junit --output {outputPath}");

        var response = await _demoApi.GetBatchResultsAsync(_currentBatchRunId);
        await _junitReporter.GenerateAsync(response.Data, outputPath);

        Console.WriteLine($"  JUnit report saved to: {outputPath}");
        Console.WriteLine();
        Console.WriteLine("  Report preview (first 20 lines):");
        Console.WriteLine("  " + new string('─', 60));

        if (File.Exists(outputPath))
        {
            var lines = await File.ReadAllLinesAsync(outputPath);
            var previewLines = lines.Take(20);
            foreach (var line in previewLines)
                Console.WriteLine($"  {line}");
            if (lines.Length > 20)
                Console.WriteLine($"  ... ({lines.Length - 20} more lines)");
        }

        return ExitCodes.Success;
    }

    private async Task<int> DemoCancelAsync()
    {
        PrintCommand("mcp-test cancel BR-20260511-DEMO01 --force");
        var response = await _demoApi.CancelRunAsync("BR-20260511-DEMO01");
        if (response.Data.TryGetValue("cancelledCases", out var count))
            Console.WriteLine($"  ✓ Cancelled {count} cases");
        return ExitCodes.Success;
    }

    private static void PrintBanner()
    {
        Console.WriteLine();
        Console.WriteLine("  ╔══════════════════════════════════════════════════════════════╗");
        Console.WriteLine("  ║           MCP Test CLI - Interactive Demo Mode              ║");
        Console.WriteLine("  ║                                                              ║");
        Console.WriteLine("  ║   CI/CD integration tool for AI testing platform             ║");
        Console.WriteLine("  ║   All data is simulated - no real server connection needed   ║");
        Console.WriteLine("  ╚══════════════════════════════════════════════════════════════╝");
        Console.WriteLine();
    }

    private static void PrintStep(string step, string label, string description)
    {
        Console.WriteLine();
        Console.WriteLine($"  ┌─ Step {step}: {label} ─────────────────────────────────────");
        Console.WriteLine($"  │ {description}");
        Console.WriteLine("  └──────────────────────────────────────────────────────────────");
        Console.WriteLine();
    }

    private static void PrintCommand(string command) => Console.WriteLine($"  $ {command}\n");

    private static void PrintSummary()
    {
        Console.WriteLine();
        Console.WriteLine("  ╔══════════════════════════════════════════════════════════════╗");
        Console.WriteLine("  ║                    Demo Complete!                            ║");
        Console.WriteLine("  ╠══════════════════════════════════════════════════════════════╣");
        Console.WriteLine("  ║                                                              ║");
        Console.WriteLine("  ║   Commands demonstrated:                                     ║");
        Console.WriteLine("  ║     ✓ auth login / auth status  - Authentication             ║");
        Console.WriteLine("  ║     ✓ projects list             - List projects              ║");
        Console.WriteLine("  ║     ✓ modules list              - List test modules          ║");
        Console.WriteLine("  ║     ✓ run --wait                - Trigger & wait for run     ║");
        Console.WriteLine("  ║     ✓ status                    - Check run progress         ║");
        Console.WriteLine("  ║     ✓ results                   - View detailed results      ║");
        Console.WriteLine("  ║     ✓ report --format junit     - Generate JUnit report     ║");
        Console.WriteLine("  ║                                                              ║");
        Console.WriteLine("  ║   Run specific demo: mcp-test demo <scenario>                ║");
        Console.WriteLine("  ║   Scenarios: auth, projects, modules, run, status,           ║");
        Console.WriteLine("  ║             results, report, cancel, full                    ║");
        Console.WriteLine("  ╚══════════════════════════════════════════════════════════════╝");
        Console.WriteLine();
    }
}
