using McpTest.Cli.Infrastructure;

namespace McpTest.Cli.Commands;

public class ServersCommand
{
    public async Task<int> ListAsync()
    {
        try
        {
            var configManager = new ConfigManager();
            var serverManager = new ServerManager(configManager);
            var servers = serverManager.GetAllServers();
            var currentServer = configManager.CurrentConfig.Current?.Server;

            if (!servers.Any())
            {
                Console.WriteLine("No servers configured. Run 'mcp-test servers add' to add a server.");
                return ExitCodes.Success;
            }

            Console.WriteLine();
            Console.WriteLine($"  {"ID",-20} {"Name",-25} {"URL",-40} {"Projects",-10} {"Current"}");
            Console.WriteLine("  " + new string('─', 100));

            foreach (var server in servers)
            {
                var isCurrent = server.Id == currentServer ? "✓" : "";
                var projectCount = server.Projects?.Count ?? 0;
                Console.WriteLine($"  {server.Id,-20} {server.Name,-25} {server.Url,-40} {projectCount,-10} {isCurrent}");
            }

            Console.WriteLine();
            return ExitCodes.Success;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"✗ Error: {ex.Message}");
            return ExitCodes.Error;
        }
    }

    public int Select(string serverId, string projectRef = null)
    {
        try
        {
            var configManager = new ConfigManager();
            var serverManager = new ServerManager(configManager);
            serverManager.SelectContext(serverId, projectRef);

            var server = configManager.CurrentConfig.FindServer(serverId);
            Console.WriteLine($"✓ Current server set to: {server.Name} ({server.Id})");

            if (!string.IsNullOrEmpty(projectRef))
            {
                Console.WriteLine($"  Project: {projectRef}");
            }

            return ExitCodes.Success;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"✗ Error: {ex.Message}");
            return ExitCodes.Error;
        }
    }

    public int Show(string serverId)
    {
        try
        {
            var configManager = new ConfigManager();
            var server = configManager.CurrentConfig.FindServer(serverId);

            if (server == null)
            {
                Console.Error.WriteLine($"✗ Server '{serverId}' not found.");
                return ExitCodes.InvalidArgs;
            }

            Console.WriteLine();
            Console.WriteLine($"  Server ID:    {server.Id}");
            Console.WriteLine($"  Name:         {server.Name}");
            Console.WriteLine($"  URL:          {server.Url}");
            Console.WriteLine($"  Description:  {server.Description ?? "N/A"}");
            Console.WriteLine($"  API Key set:  {!string.IsNullOrEmpty(server.ApiKey)}");

            if (server.Projects?.Any() == true)
            {
                Console.WriteLine();
                Console.WriteLine("  Projects:");
                Console.WriteLine($"    {"ID",-15} {"Name",-25} {"Modules",-30} {"Env"}");
                Console.WriteLine("    " + new string('─', 80));
                foreach (var project in server.Projects)
                {
                    var modules = project.Modules?.Any() == true ? string.Join(",", project.Modules) : "";
                    Console.WriteLine($"    {project.Id,-15} {project.Name,-25} {modules,-30} {project.Environment ?? ""}");
                }
            }

            var credentialStore = new MultiServerCredentialStore();
            var hasToken = !string.IsNullOrEmpty(credentialStore.Load(server.Id));
            Console.WriteLine();
            Console.WriteLine($"  Token stored: {hasToken}");

            return ExitCodes.Success;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"✗ Error: {ex.Message}");
            return ExitCodes.Error;
        }
    }

    public int Add(string id, string name, string url, string description = null)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(id))
            {
                Console.Error.WriteLine("Error: Server ID is required (--id)");
                return ExitCodes.InvalidArgs;
            }

            if (string.IsNullOrWhiteSpace(url))
            {
                Console.Error.WriteLine("Error: Server URL is required (--url)");
                return ExitCodes.InvalidArgs;
            }

            var configManager = new ConfigManager();
            var serverManager = new ServerManager(configManager);

            var server = new ServerEntry
            {
                Id = id,
                Name = string.IsNullOrEmpty(name) ? id : name,
                Url = url,
                Description = description
            };

            serverManager.AddServer(server);

            Console.WriteLine($"✓ Server added: {server.Name} ({server.Id})");
            Console.WriteLine($"  URL: {server.Url}");
            Console.WriteLine();
            Console.WriteLine("Next steps:");
            Console.WriteLine($"  Login:   mcp-test servers login {server.Id} <username> <password>");
            Console.WriteLine($"  Select:  mcp-test servers select {server.Id}");

            return ExitCodes.Success;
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

    public int Remove(string serverId)
    {
        try
        {
            var configManager = new ConfigManager();
            var serverManager = new ServerManager(configManager);
            serverManager.RemoveServer(serverId);

            Console.WriteLine($"✓ Server removed: {serverId}");

            return ExitCodes.Success;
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

    public async Task<int> LoginAsync(string serverId, string username, string password, bool outputToken = false)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(serverId))
            {
                Console.Error.WriteLine("Error: Server ID is required");
                return ExitCodes.InvalidArgs;
            }

            if (string.IsNullOrWhiteSpace(username))
            {
                Console.Error.WriteLine("Error: Username is required");
                return ExitCodes.InvalidArgs;
            }

            if (string.IsNullOrWhiteSpace(password))
            {
                Console.Error.WriteLine("Error: Password is required");
                return ExitCodes.InvalidArgs;
            }

            var configManager = new ConfigManager();
            var server = configManager.CurrentConfig.FindServer(serverId);

            if (server == null)
            {
                Console.Error.WriteLine($"✗ Server '{serverId}' not found. Run 'mcp-test servers list' to see available servers.");
                return ExitCodes.InvalidArgs;
            }

            var resolvedUrl = configManager.CurrentConfig.ResolveEnvVars(server.Url);

            var token = await AuthCommand.LoginAndGetTokenAsync(resolvedUrl, username, password);

            if (string.IsNullOrEmpty(token))
            {
                Console.Error.WriteLine("✗ Login failed. Invalid username or password.");
                return ExitCodes.Error;
            }

            var credentialStore = new MultiServerCredentialStore();
            credentialStore.Save(server.Id, token);

            if (outputToken)
            {
                Console.Out.WriteLine(token);
                Console.Out.Flush();
            }
            else
            {
                Console.WriteLine($"✓ Authenticated successfully.");
                Console.WriteLine($"  Server: {server.Name} ({server.Id})");
                Console.WriteLine($"  URL: {resolvedUrl}");
                Console.WriteLine($"  User: {username}");
                Console.WriteLine($"  Token saved to credentials store for server '{server.Id}'");
            }

            return ExitCodes.Success;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"✗ Error: {ex.Message}");
            return ExitCodes.Error;
        }
    }
}
