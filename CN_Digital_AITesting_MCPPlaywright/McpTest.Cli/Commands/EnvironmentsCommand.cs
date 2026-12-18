using McpTest.Cli.Infrastructure;
using McpTest.Cli.Models;

namespace McpTest.Cli.Commands;

public class EnvironmentsCommand
{
    public async Task<int> ListAsync(long projectId, string projectName = null, string serverRef = null)
    {
        try
        {
            var configManager = new ConfigManager();
            var serverManager = new ServerManager(configManager);
            var client = serverManager.CreateApiClient(serverRef);
            long effectiveProjectId = await ResolveProjectId(projectId, projectName, configManager, client);
            
            var response = await client.GetEnvironmentsAsync(effectiveProjectId);
            
            if (response.Tag != 1)
            {
                Console.Error.WriteLine($"Error: {response.Message}");
                return ExitCodes.Error;
            }

            var projectsResponse = await client.GetProjectsAsync();
            var projectNameDisplay = projectsResponse.Tag == 1 && projectsResponse.Data != null 
                ? projectsResponse.Data.FirstOrDefault(p => p.Id == effectiveProjectId)?.Name 
                : null;

            if (response.Data == null || !response.Data.Any())
            {
                Console.WriteLine($"No environments found for project {(projectNameDisplay ?? effectiveProjectId.ToString())}.");
                return ExitCodes.Success;
            }

            Console.WriteLine();
            Console.WriteLine($"Project: {projectNameDisplay ?? effectiveProjectId.ToString()}");
            Console.WriteLine();
            Console.WriteLine($"  {"ID",-15} {"Name",-20} {"Default",-10} {"Target URL"}");
            Console.WriteLine("  " + new string('─', 80));
            
            foreach (var env in response.Data)
            {
                var isDefault = env.IsDefault ? "✓" : "";
                Console.WriteLine($"  {env.Id,-15} {env.Name,-20} {isDefault,-10} {env.TargetServerUrl}");
            }
            
            Console.WriteLine();
            return ExitCodes.Success;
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

    private async Task<long> ResolveProjectId(long projectId, string projectName, ConfigManager config, ApiClient client)
    {
        if (projectId > 0)
            return projectId;
        
        if (!string.IsNullOrEmpty(projectName))
        {
            var projectsResponse = await client.GetProjectsAsync();
            if (projectsResponse.Tag == 1 && projectsResponse.Data != null)
            {
                var project = projectsResponse.Data.FirstOrDefault(p => 
                    p.Name.Equals(projectName, StringComparison.OrdinalIgnoreCase));
                if (project != null)
                {
                    return project.Id;
                }
                
                Console.Error.WriteLine($"✗ Project '{projectName}' not found. Available projects:");
                foreach (var p in projectsResponse.Data)
                {
                    Console.Error.WriteLine($"  - {p.Name} (ID: {p.Id})");
                }
                throw new InvalidOperationException($"Project '{projectName}' not found");
            }
        }
        
        if (config.ProjectId.HasValue)
            return config.ProjectId.Value;
        
        throw new InvalidOperationException("Project not specified. Use --project <id/name> or set default project in config.");
    }
}