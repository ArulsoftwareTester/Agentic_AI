using McpTest.Cli.Infrastructure;

namespace McpTest.Cli.Commands;

public class ProjectsCommand
{
    public async Task<int> ListAsync(string serverRef = null)
    {
        try
        {
            var configManager = new ConfigManager();
            var serverManager = new ServerManager(configManager);
            var client = serverManager.CreateApiClient(serverRef);
            var response = await client.GetProjectsAsync();
            
            if (response.Tag != 1)
            {
                Console.Error.WriteLine($"Error: {response.Message}");
                return ExitCodes.Error;
            }

            if (response.Data == null || !response.Data.Any())
            {
                Console.WriteLine("No projects found.");
                return ExitCodes.Success;
            }

            Console.WriteLine();
            Console.WriteLine($"  {"ID",-8} {"Name",-30} {"Description"}");
            Console.WriteLine("  " + new string('─', 80));
            
            foreach (var project in response.Data)
            {
                Console.WriteLine($"  {project.Id,-8} {project.Name,-30} {project.Description}");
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
