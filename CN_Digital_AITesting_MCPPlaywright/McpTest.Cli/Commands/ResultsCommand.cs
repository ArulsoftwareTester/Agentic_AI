using McpTest.Cli.Infrastructure;

namespace McpTest.Cli.Commands;

public class ResultsCommand
{
    public async Task<int> ExecuteAsync(string batchRunId, string serverRef = null)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(batchRunId))
            {
                Console.Error.WriteLine("Error: Batch Run ID is required");
                return ExitCodes.InvalidArgs;
            }

            var configManager = new ConfigManager();
            var serverManager = new ServerManager(configManager);
            var client = serverManager.CreateApiClient(serverRef);
            var response = await client.GetBatchResultsAsync(batchRunId);

            if (response.Tag != 1)
            {
                Console.Error.WriteLine($"Error: {response.Message}");
                return ExitCodes.Error;
            }

            var data = response.Data;
            if (data == null)
            {
                Console.Error.WriteLine($"Batch run results not found: {batchRunId}");
                return ExitCodes.Error;
            }

            Console.WriteLine();
            Console.WriteLine($"Batch Run: {data.BatchRunId}");
            Console.WriteLine($"Status: {data.Status}");
            Console.WriteLine();
            Console.WriteLine($"Summary: {data.Summary.Passed} passed, {data.Summary.Failed} failed ({data.Summary.Total} total)");
            Console.WriteLine();

            if (data.Cases != null && data.Cases.Any())
            {
                Console.WriteLine($"{"Test Case",-40} {"Module",-15} {"Result",-8} {"Duration"}");
                Console.WriteLine("  " + new string('─', 70));

                foreach (var c in data.Cases)
                {
                    var resultIcon = c.RunResult == "Success" ? "✓ PASS" : c.RunResult == "Failure" ? "✗ FAIL" : c.RunResult;
                    Console.WriteLine($"  {c.TestName,-40} {c.Module,-15} {resultIcon,-8} {c.DurationSeconds}s");

                    if (!string.IsNullOrEmpty(c.IssueSummary))
                    {
                        Console.WriteLine($"         Issue: {c.IssueSummary}");
                    }
                }
            }

            Console.WriteLine();
            return data.Summary.Failed > 0 ? ExitCodes.TestFailure : ExitCodes.Success;
        }
        catch (UnauthorizedAccessException ex)
        {
            Console.Error.WriteLine($"✗ Unauthorized: {ex.Message}");
            return ExitCodes.NotAuthenticated;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"✗ Error: {ex.Message}");
            return ExitCodes.Error;
        }
    }
}
