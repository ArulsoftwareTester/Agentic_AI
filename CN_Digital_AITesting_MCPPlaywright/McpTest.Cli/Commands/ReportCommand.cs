using McpTest.Cli.Infrastructure;
using McpTest.Cli.Reporters;

namespace McpTest.Cli.Commands;

public class ReportCommand
{
    public async Task<int> ExecuteAsync(string batchRunId, string format, string outputPath, string serverRef = null)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(batchRunId))
            {
                Console.Error.WriteLine("Error: Batch Run ID is required");
                return ExitCodes.InvalidArgs;
            }

            if (string.IsNullOrWhiteSpace(format))
                format = "junit";

            if (string.IsNullOrWhiteSpace(outputPath))
            {
                var extension = format.ToLowerInvariant() switch
                {
                    "html" => "html",
                    "junit" => "xml",
                    "summary" => "json",
                    _ => "xml"
                };
                outputPath = Path.Combine(Directory.GetCurrentDirectory(),
                    $"mcp-test-report-{batchRunId}.{extension}");
            }

            var configManager = new ConfigManager();
            var serverManager = new ServerManager(configManager);
            var client = serverManager.CreateApiClient(serverRef);
            
            var effectiveBatchRunId = batchRunId;
            
            if (batchRunId.Equals("BR-LATEST", StringComparison.OrdinalIgnoreCase))
            {
                effectiveBatchRunId = GetLatestBatchRunId(client);
                Console.WriteLine($"Using latest batch run: {effectiveBatchRunId}");
            }

            var response = await client.GetBatchResultsAsync(effectiveBatchRunId);

            if (response.Tag != 1)
            {
                Console.Error.WriteLine($"Error: {response.Message}");
                return ExitCodes.Error;
            }

            var data = response.Data;
            if (data == null)
            {
                Console.Error.WriteLine($"Batch run results not found: {effectiveBatchRunId}");
                return ExitCodes.Error;
            }

            var outputDir = Path.GetDirectoryName(outputPath);
            if (!string.IsNullOrEmpty(outputDir) && !Directory.Exists(outputDir))
            {
                Directory.CreateDirectory(outputDir);
            }

            switch (format.ToLowerInvariant())
            {
                case "html":
                    var htmlReporter = new HtmlReporter();
                    await htmlReporter.GenerateAsync(data, outputPath);
                    break;
                
                case "junit":
                    var junitReporter = new JUnitReporter();
                    await junitReporter.GenerateAsync(data, outputPath);
                    break;
                
                case "summary":
                    var summaryReporter = new SummaryReporter();
                    await summaryReporter.GenerateAsync(data, outputPath);
                    break;
                
                default:
                    Console.Error.WriteLine($"Unsupported format: {format}. Supported formats: html, junit, summary");
                    return ExitCodes.InvalidArgs;
            }

            Console.WriteLine($"✓ Report generated: {outputPath}");
            
            if (File.Exists(outputPath))
            {
                var fileInfo = new FileInfo(outputPath);
                Console.WriteLine($"  Size: {fileInfo.Length} bytes");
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

    private string GetLatestBatchRunId(ApiClient client)
    {
        throw new NotSupportedException("BR-LATEST is not supported. Please provide a specific Batch Run ID.");
    }
}
