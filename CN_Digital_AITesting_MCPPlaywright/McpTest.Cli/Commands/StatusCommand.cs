using McpTest.Cli.Infrastructure;

namespace McpTest.Cli.Commands;

public class StatusCommand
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
            var response = await client.GetBatchStatusAsync(batchRunId);

            if (response.Tag != 1)
            {
                Console.Error.WriteLine($"Error: {response.Message}");
                return ExitCodes.Error;
            }

            var d = response.Data;
            if (d == null)
            {
                Console.Error.WriteLine($"Batch run not found: {batchRunId}");
                return ExitCodes.Error;
            }

            Console.WriteLine();
            Console.WriteLine($"Batch Run: {d.BatchRunId}");
            Console.WriteLine($"Status: {d.Status}");

            var pct = d.TotalCases > 0 ? (int)((double)d.FinishedCases / d.TotalCases * 100) : 0;
            var filled = Math.Max(0, Math.Min(20, pct / 5));
            var empty = 20 - filled;
            var bar = new string('█', filled) + new string('░', empty);

            Console.WriteLine($"Progress: [{bar}] {d.FinishedCases}/{d.TotalCases} ({pct}%)");
            Console.WriteLine();
            Console.WriteLine($"Summary:");
            Console.WriteLine($"  Total: {d.TotalCases}");
            Console.WriteLine($"  Finished: {d.FinishedCases}");
            Console.WriteLine($"  Passed: {d.PassedCases}");
            Console.WriteLine($"  Failed: {d.FailedCases}");
            Console.WriteLine($"  Running: {d.RunningCases}");
            Console.WriteLine($"  Queued: {d.QueuedCases}");
            Console.WriteLine($"  Cancelled: {d.CancelledCases}");
            Console.WriteLine($"  Elapsed: {d.ElapsedSeconds}s");

            if (d.Modules?.Any() == true)
            {
                Console.WriteLine();
                Console.WriteLine("Module Breakdown:");
                Console.WriteLine($"  {"Module",-20} {"Progress",-22} {"Passed/Failed"}");
                Console.WriteLine("  " + new string('─', 50));

                foreach (var m in d.Modules)
                {
                    var mPct = m.Total > 0 ? (int)((double)(m.Passed + m.Failed) / m.Total * 100) : 0;
                    var mFilled = Math.Max(0, Math.Min(20, mPct / 5));
                    var mEmpty = 20 - mFilled;
                    Console.WriteLine($"  {m.Module,-20} [{new string('█', mFilled)}{new string('░', mEmpty)}] {m.Passed} passed, {m.Failed} failed{(m.Pending > 0 ? $", {m.Pending} pending" : "")}");
                }
            }

            Console.WriteLine();
            return ExitCodes.Success;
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
