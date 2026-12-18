using McpTest.Cli.Infrastructure;

namespace McpTest.Cli.Commands;

public class CancelCommand
{
    public async Task<int> ExecuteAsync(string batchRunId, bool force, string serverRef = null)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(batchRunId))
            {
                Console.Error.WriteLine("Error: Batch Run ID is required");
                return ExitCodes.InvalidArgs;
            }

            if (!force)
            {
                Console.Write($"Are you sure you want to cancel batch run {batchRunId}? (y/N): ");
                var response = Console.ReadLine();
                if (!response?.Trim().Equals("y", StringComparison.OrdinalIgnoreCase) ?? true)
                {
                    Console.WriteLine("Operation cancelled.");
                    return ExitCodes.Success;
                }
            }

            var configManager = new ConfigManager();
            var serverManager = new ServerManager(configManager);
            var client = serverManager.CreateApiClient(serverRef);
            var result = await client.CancelRunAsync(batchRunId);

            if (result.Tag != 1)
            {
                Console.Error.WriteLine($"Error: {result.Message}");
                return ExitCodes.Error;
            }

            if (result.Data != null && result.Data.TryGetValue("cancelledCases", out var count))
            {
                Console.WriteLine($"✓ Cancelled {count} test cases");
            }
            else
            {
                Console.WriteLine($"✓ Batch run {batchRunId} cancelled");
            }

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
