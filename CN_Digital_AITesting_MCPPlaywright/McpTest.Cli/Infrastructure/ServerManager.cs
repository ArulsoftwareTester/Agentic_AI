namespace McpTest.Cli.Infrastructure;

public class ServerManager
{
    private readonly ConfigManager _configManager;
    private readonly McpTestConfig _config;

    public ServerManager(ConfigManager configManager)
    {
        _configManager = configManager ?? throw new ArgumentNullException(nameof(configManager));
        _config = configManager.CurrentConfig;
    }

    public McpTestConfig Config => _config;

    /// <summary>
    /// 解析服务器：--server 参数 > current.server > 旧 server 字段
    /// </summary>
    public ServerEntry ResolveServer(string serverRef = null)
    {
        if (!string.IsNullOrEmpty(serverRef))
        {
            var server = _config.FindServer(serverRef);
            if (server != null) return server;
            throw new InvalidOperationException($"Server '{serverRef}' not found. Run 'mcp-test servers list' to see available servers.");
        }

        if (!string.IsNullOrEmpty(_config.Current?.Server))
        {
            var server = _config.FindServer(_config.Current.Server);
            if (server != null) return server;
        }

        if (_config.Servers?.Any() == true)
            return _config.Servers.First();

        if (!string.IsNullOrEmpty(_config.Server))
        {
            return new ServerEntry
            {
                Id = "default-server",
                Name = "Default Server",
                Url = _config.Server,
                ApiKey = _config.ApiKey
            };
        }

        throw new InvalidOperationException("No server configured. Run 'mcp-test servers add' or 'mcp-test auth login'.");
    }

    /// <summary>
    /// 解析 API Key：server.ApiKey > 凭证存储 > 旧 config.ApiKey
    /// </summary>
    public string ResolveApiKey(ServerEntry server)
    {
        if (!string.IsNullOrEmpty(server.ApiKey))
            return _config.ResolveEnvVars(server.ApiKey);

        var credentialStore = new MultiServerCredentialStore();
        var storedToken = credentialStore.Load(server.Id);
        if (!string.IsNullOrEmpty(storedToken))
            return storedToken;

        if (!string.IsNullOrEmpty(_config.ApiKey))
            return _config.ResolveEnvVars(_config.ApiKey);

        throw new InvalidOperationException($"No API key for server '{server.Id}'. Run 'mcp-test servers login {server.Id}'.");
    }

    /// <summary>
    /// 解析项目：explicit projectRef > current.project > server 的第一个项目 > 旧 config.Project
    /// </summary>
    public ProjectEntry ResolveProject(ServerEntry server, string projectRef = null)
    {
        if (!string.IsNullOrEmpty(projectRef))
        {
            var proj = server.Projects?.FirstOrDefault(p =>
                p.Id?.Equals(projectRef, StringComparison.OrdinalIgnoreCase) == true ||
                p.Name?.Equals(projectRef, StringComparison.OrdinalIgnoreCase) == true);
            if (proj != null) return proj;

            return new ProjectEntry { Id = projectRef };
        }

        if (!string.IsNullOrEmpty(_config.Current?.Project))
        {
            var proj = server.Projects?.FirstOrDefault(p =>
                p.Id?.Equals(_config.Current.Project, StringComparison.OrdinalIgnoreCase) == true ||
                p.Name?.Equals(_config.Current.Project, StringComparison.OrdinalIgnoreCase) == true);
            if (proj != null) return proj;
            return new ProjectEntry { Id = _config.Current.Project };
        }

        if (server.Projects?.Any() == true)
            return server.Projects.First();

        if (!string.IsNullOrEmpty(_config.Project))
            return new ProjectEntry { Id = _config.Project };

        return null;
    }

    /// <summary>
    /// 创建指向特定服务器的 ApiClient
    /// </summary>
    public ApiClient CreateApiClient(string serverRef = null)
    {
        var server = ResolveServer(serverRef);
        var apiKey = ResolveApiKey(server);
        var resolvedUrl = _config.ResolveEnvVars(server.Url);
        var timeout = _config.Run?.Timeout > 0 ? _config.Run.Timeout : 600;
        return ApiClient.Create(resolvedUrl, apiKey, timeout);
    }

    public List<ServerEntry> GetAllServers()
    {
        return _config.Servers ?? new List<ServerEntry>();
    }

    public void SelectContext(string serverId, string projectRef = null)
    {
        var server = _config.FindServer(serverId);
        if (server == null)
            throw new InvalidOperationException($"Server '{serverId}' not found.");

        _config.Current = new CurrentContext { Server = server.Id };

        if (!string.IsNullOrEmpty(projectRef))
        {
            var proj = ResolveProject(server, projectRef);
            _config.Current.Project = proj?.Id ?? proj?.Name ?? projectRef;
        }

        _configManager.Save();
    }

    public void AddServer(ServerEntry server)
    {
        if (string.IsNullOrEmpty(server.Id))
            throw new InvalidOperationException("Server ID is required.");

        if (_config.Servers == null) _config.Servers = new List<ServerEntry>();

        if (_config.Servers.Any(s => s.Id == server.Id))
            throw new InvalidOperationException($"Server '{server.Id}' already exists.");

        _config.Servers.Add(server);
        _configManager.Save();
    }

    public void RemoveServer(string serverId)
    {
        var server = _config.FindServer(serverId);
        if (server == null)
            throw new InvalidOperationException($"Server '{serverId}' not found.");

        _config.Servers.Remove(server);

        if (_config.Current?.Server == server.Id)
        {
            _config.Current = null;
        }

        var credentialStore = new MultiServerCredentialStore();
        credentialStore.Remove(server.Id);

        _configManager.Save();
    }
}
