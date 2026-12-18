using YamlDotNet.Serialization;
using YamlDotNet.Serialization.NamingConventions;

namespace McpTest.Cli.Infrastructure;

public class McpTestConfig
{
    public int Version { get; set; } = 1;
    public string Server { get; set; }
    public string Project { get; set; }
    public string Environment { get; set; }
    public string ApiKey { get; set; }
    /// <summary>
    /// Web UI 基础 URL（前后端约定字段，与 appsettings.json 中的 WebUiBaseUrl 一致）
    /// </summary>
    public string WebUiBaseUrl { get; set; }
    public RunConfig Run { get; set; } = new();
    public ReportingConfig Reporting { get; set; } = new();
    public CiConfig CI { get; set; } = new();

    /// <summary>
    /// 多服务器配置（场景二：多服务器多项目）
    /// </summary>
    public List<ServerEntry> Servers { get; set; } = new();

    /// <summary>
    /// 当前激活上下文（服务器 + 项目）
    /// </summary>
    public CurrentContext Current { get; set; }

    public string ResolveEnvVars(string value)
    {
        if (string.IsNullOrEmpty(value)) return value;

        var pattern = @"\$\{(\w+)\}";
        return System.Text.RegularExpressions.Regex.Replace(value, pattern, match =>
        {
            var envVar = match.Groups[1].Value;
            return System.Environment.GetEnvironmentVariable(envVar) ?? match.Value;
        });
    }

    public string GetResolvedServer() => ResolveEnvVars(Server);
    public string GetResolvedApiKey() => ResolveEnvVars(ApiKey);
    public string GetResolvedWebUiBaseUrl() => ResolveEnvVars(WebUiBaseUrl);

    /// <summary>
    /// 按 Id 精确匹配，再按 Name 模糊匹配查找服务器
    /// </summary>
    public ServerEntry FindServer(string idOrName)
    {
        if (Servers == null || !Servers.Any()) return null;

        return Servers.FirstOrDefault(s => s.Id == idOrName)
            ?? Servers.FirstOrDefault(s =>
                s.Name?.Equals(idOrName, StringComparison.OrdinalIgnoreCase) == true);
    }
}

public class RunConfig
{
    public List<string> Modules { get; set; } = new();
    public string Suite { get; set; }
    public string TestCases { get; set; }
    public int Timeout { get; set; } = 600;
    public int PollInterval { get; set; } = 10;
    public int Retries { get; set; } = 0;
    public string CallbackUrl { get; set; }
    public bool Headless { get; set; } = false;
    public string Browser { get; set; } = "chrome";
    public bool SkipOnFailure { get; set; } = false;
}

public class ReportingConfig
{
    public string Format { get; set; } = "human";
    public string Output { get; set; }
    public string ArtifactDir { get; set; } = "./test-results";
    public bool PublishToServer { get; set; } = false;
    public List<string> Formats { get; set; } = new() { "junit", "html" };
}

public class CiConfig
{
    public bool Enabled { get; set; } = false;
    public string Provider { get; set; } = "azure";
    public bool BlockPipeline { get; set; } = false;
    public int FailThreshold { get; set; } = 0;
    public bool UploadArtifacts { get; set; } = true;
}

public class ServerEntry
{
    public string Id { get; set; }
    public string Name { get; set; }
    public string Url { get; set; }
    public string FrontendUrl { get; set; }
    public string ApiKey { get; set; }
    public string Description { get; set; }
    public List<ProjectEntry> Projects { get; set; } = new();
}

public class ProjectEntry
{
    public string Id { get; set; }
    public string Name { get; set; }
    public List<string> Modules { get; set; } = new();
    public string Environment { get; set; }
}

public class CurrentContext
{
    public string Server { get; set; }
    public string Project { get; set; }
}

public class ConfigManager
{
    private static readonly string[] SearchPaths =
    {
        ".mcp-test.yml",
        ".mcp-test.yaml",
        "./config/.mcp-test.yml",
        "./.ci/.mcp-test.yml"
    };

    private static readonly string UserConfigPath =
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
            ".mcp-test", "config.yml");

    private static readonly string CredentialsPath =
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
            ".mcp-test", "credentials");

    private McpTestConfig _config;

    public ConfigManager()
    {
        _config = LoadConfig();
    }

    public ConfigManager(string configPath)
    {
        _config = LoadConfig(configPath);
    }

    public string ConfigPath => UserConfigPath;
    public McpTestConfig CurrentConfig => _config;

    public string Server
    {
        get => _config.Server;
        set => _config.Server = value;
    }

    public string ApiKey
    {
        get => _config.ApiKey;
        set => _config.ApiKey = value;
    }

    public long? ProjectId
    {
        get 
        { 
            if (string.IsNullOrEmpty(_config.Project)) 
                return null; 
            if (long.TryParse(_config.Project, out long id))
                return id;
            return null;
        }
        set => _config.Project = value?.ToString();
    }

    public long? EnvironmentId
    {
        get 
        { 
            if (string.IsNullOrEmpty(_config.Environment)) 
                return null; 
            if (long.TryParse(_config.Environment, out long id))
                return id;
            return null;
        }
        set => _config.Environment = value?.ToString();
    }
    
    public string ProjectName
    {
        get 
        { 
            if (string.IsNullOrEmpty(_config.Project))
                return null;
            if (long.TryParse(_config.Project, out _))
                return null;
            return _config.Project;
        }
    }

    public int Timeout => _config.Run.Timeout;
    public int PollInterval => _config.Run.PollInterval;
    public bool Headless => _config.Run.Headless;

    public McpTestConfig LoadConfig(string explicitPath = null)
    {
        var config = new McpTestConfig();

        var userConfig = LoadFromFile(UserConfigPath);
        if (userConfig != null) config = Merge(config, userConfig);

        var projectConfigPath = explicitPath ?? FindProjectConfig();
        if (projectConfigPath != null)
        {
            var projectConfig = LoadFromFile(projectConfigPath);
            if (projectConfig != null) config = Merge(config, projectConfig);
        }

        ApplyEnvironmentOverrides(config);

        MigrateLegacyToServers(config);

        return config;
    }

    /// <summary>
    /// 向后兼容迁移：当 servers 为空但旧 server 字段有值时，自动合成 default-server 条目
    /// </summary>
    private void MigrateLegacyToServers(McpTestConfig config)
    {
        if (config.Servers?.Any() == true)
        {
            foreach (var server in config.Servers)
            {
                if (string.IsNullOrEmpty(server.FrontendUrl) && !string.IsNullOrEmpty(server.Url))
                {
                    try
                    {
                        var apiUri = new Uri(server.Url);
                        if (apiUri.Port == 8081)
                        {
                            server.FrontendUrl = $"{apiUri.Scheme}://{apiUri.Host}:85";
                        }
                    }
                    catch
                    {
                    }
                }
            }
            return;
        }

        if (!string.IsNullOrEmpty(config.Server))
        {
            var projects = new List<ProjectEntry>();
            if (!string.IsNullOrEmpty(config.Project))
            {
                projects.Add(new ProjectEntry
                {
                    Id = config.Project,
                    Modules = config.Run?.Modules ?? new List<string>(),
                    Environment = config.Environment
                });
            }

            string frontendUrl = null;
            try
            {
                var apiUri = new Uri(config.Server);
                if (apiUri.Port == 8081)
                {
                    frontendUrl = $"{apiUri.Scheme}://{apiUri.Host}:85";
                }
            }
            catch
            {
            }

            config.Servers = new List<ServerEntry>
            {
                new ServerEntry
                {
                    Id = "default-server",
                    Name = "Default Server",
                    Url = config.Server,
                    FrontendUrl = frontendUrl,
                    ApiKey = config.ApiKey,
                    Projects = projects
                }
            };

            config.Current ??= new CurrentContext { Server = "default-server" };
            if (string.IsNullOrEmpty(config.Current.Server))
                config.Current.Server = "default-server";
        }
    }

    public void Save()
    {
        var dir = Path.GetDirectoryName(UserConfigPath);
        if (!Directory.Exists(dir)) Directory.CreateDirectory(dir);

        var serializer = new SerializerBuilder()
            .WithNamingConvention(CamelCaseNamingConvention.Instance)
            .Build();

        File.WriteAllText(UserConfigPath, serializer.Serialize(_config));
    }

    public void SaveProjectConfig(string path)
    {
        var dir = Path.GetDirectoryName(path);
        if (!Directory.Exists(dir)) Directory.CreateDirectory(dir);

        var serializer = new SerializerBuilder()
            .WithNamingConvention(CamelCaseNamingConvention.Instance)
            .Build();

        File.WriteAllText(path, serializer.Serialize(_config));
    }

    public void Clear()
    {
        _config = new McpTestConfig();
        if (File.Exists(UserConfigPath)) File.Delete(UserConfigPath);
        if (File.Exists(CredentialsPath)) File.Delete(CredentialsPath);
    }

    public void InitProjectConfig(string path = ".mcp-test.yml")
    {
        var defaultConfig = new McpTestConfig
        {
            Server = "${MCP_TEST_SERVER}",
            Project = "${MCP_TEST_PROJECT}",
            ApiKey = "${MCP_TEST_TOKEN}",
            Run = new RunConfig
            {
                Timeout = 120,
                PollInterval = 5,
                Headless = true
            },
            Reporting = new ReportingConfig
            {
                Formats = new List<string> { "junit", "html" },
                ArtifactDir = "./test-results"
            },
            CI = new CiConfig
            {
                Enabled = true,
                BlockPipeline = false
            }
        };

        var serializer = new SerializerBuilder()
            .WithNamingConvention(CamelCaseNamingConvention.Instance)
            .Build();

        File.WriteAllText(path, serializer.Serialize(defaultConfig));
    }

    private string FindProjectConfig()
    {
        var currentDir = Directory.GetCurrentDirectory();
        var dir = new DirectoryInfo(currentDir);

        while (dir != null)
        {
            foreach (var path in SearchPaths)
            {
                var fullPath = Path.Combine(dir.FullName, path);
                if (File.Exists(fullPath)) return fullPath;
            }
            dir = dir.Parent;
        }
        return null;
    }

    private McpTestConfig LoadFromFile(string path)
    {
        if (!File.Exists(path)) return null;

        try
        {
            var deserializer = new DeserializerBuilder()
                .WithNamingConvention(CamelCaseNamingConvention.Instance)
                .IgnoreUnmatchedProperties()
                .Build();

            return deserializer.Deserialize<McpTestConfig>(File.ReadAllText(path));
        }
        catch
        {
            return null;
        }
    }

    private McpTestConfig Merge(McpTestConfig baseConfig, McpTestConfig overrideConfig)
    {
        if (!string.IsNullOrEmpty(overrideConfig.Server)) baseConfig.Server = overrideConfig.Server;
        if (!string.IsNullOrEmpty(overrideConfig.Project)) baseConfig.Project = overrideConfig.Project;
        if (!string.IsNullOrEmpty(overrideConfig.Environment)) baseConfig.Environment = overrideConfig.Environment;
        if (!string.IsNullOrEmpty(overrideConfig.ApiKey)) baseConfig.ApiKey = overrideConfig.ApiKey;
        if (!string.IsNullOrEmpty(overrideConfig.WebUiBaseUrl)) baseConfig.WebUiBaseUrl = overrideConfig.WebUiBaseUrl;
        
        if (overrideConfig.Run != null)
        {
            if (overrideConfig.Run.Modules?.Any() == true) baseConfig.Run.Modules = overrideConfig.Run.Modules;
            if (!string.IsNullOrEmpty(overrideConfig.Run.Suite)) baseConfig.Run.Suite = overrideConfig.Run.Suite;
            if (!string.IsNullOrEmpty(overrideConfig.Run.TestCases)) baseConfig.Run.TestCases = overrideConfig.Run.TestCases;
            if (overrideConfig.Run.Timeout > 0) baseConfig.Run.Timeout = overrideConfig.Run.Timeout;
            if (overrideConfig.Run.PollInterval > 0) baseConfig.Run.PollInterval = overrideConfig.Run.PollInterval;
            if (overrideConfig.Run.Retries >= 0) baseConfig.Run.Retries = overrideConfig.Run.Retries;
            if (!string.IsNullOrEmpty(overrideConfig.Run.CallbackUrl)) baseConfig.Run.CallbackUrl = overrideConfig.Run.CallbackUrl;
            baseConfig.Run.Headless = overrideConfig.Run.Headless;
            if (!string.IsNullOrEmpty(overrideConfig.Run.Browser)) baseConfig.Run.Browser = overrideConfig.Run.Browser;
            baseConfig.Run.SkipOnFailure = overrideConfig.Run.SkipOnFailure;
        }

        if (overrideConfig.Reporting != null)
        {
            if (!string.IsNullOrEmpty(overrideConfig.Reporting.Format)) baseConfig.Reporting.Format = overrideConfig.Reporting.Format;
            if (!string.IsNullOrEmpty(overrideConfig.Reporting.Output)) baseConfig.Reporting.Output = overrideConfig.Reporting.Output;
            if (!string.IsNullOrEmpty(overrideConfig.Reporting.ArtifactDir)) baseConfig.Reporting.ArtifactDir = overrideConfig.Reporting.ArtifactDir;
            baseConfig.Reporting.PublishToServer = overrideConfig.Reporting.PublishToServer;
            if (overrideConfig.Reporting.Formats?.Any() == true) baseConfig.Reporting.Formats = overrideConfig.Reporting.Formats;
        }

        if (overrideConfig.CI != null)
        {
            baseConfig.CI.Enabled = overrideConfig.CI.Enabled;
            if (!string.IsNullOrEmpty(overrideConfig.CI.Provider)) baseConfig.CI.Provider = overrideConfig.CI.Provider;
            baseConfig.CI.BlockPipeline = overrideConfig.CI.BlockPipeline;
            if (overrideConfig.CI.FailThreshold >= 0) baseConfig.CI.FailThreshold = overrideConfig.CI.FailThreshold;
            baseConfig.CI.UploadArtifacts = overrideConfig.CI.UploadArtifacts;
        }

        if (overrideConfig.Servers?.Any() == true)
        {
            baseConfig.Servers = overrideConfig.Servers;
        }

        if (overrideConfig.Current != null)
        {
            baseConfig.Current ??= new CurrentContext();
            if (!string.IsNullOrEmpty(overrideConfig.Current.Server))
                baseConfig.Current.Server = overrideConfig.Current.Server;
            if (!string.IsNullOrEmpty(overrideConfig.Current.Project))
                baseConfig.Current.Project = overrideConfig.Current.Project;
        }

        return baseConfig;
    }

    private void ApplyEnvironmentOverrides(McpTestConfig config)
    {
        var server = System.Environment.GetEnvironmentVariable("MCP_TEST_SERVER");
        if (!string.IsNullOrEmpty(server)) config.Server = server;

        var apiKey = System.Environment.GetEnvironmentVariable("MCP_TEST_API_KEY");
        if (!string.IsNullOrEmpty(apiKey)) config.ApiKey = apiKey;

        var token = System.Environment.GetEnvironmentVariable("MCP_TEST_TOKEN");
        if (!string.IsNullOrEmpty(token)) config.ApiKey = token;

        var project = System.Environment.GetEnvironmentVariable("MCP_TEST_PROJECT");
        if (!string.IsNullOrEmpty(project)) config.Project = project;

        var env = System.Environment.GetEnvironmentVariable("MCP_TEST_ENVIRONMENT");
        if (!string.IsNullOrEmpty(env)) config.Environment = env;

        var timeout = System.Environment.GetEnvironmentVariable("MCP_TEST_TIMEOUT");
        if (!string.IsNullOrEmpty(timeout) && int.TryParse(timeout, out var t)) config.Run.Timeout = t;

        var headless = System.Environment.GetEnvironmentVariable("MCP_TEST_HEADLESS");
        if (!string.IsNullOrEmpty(headless)) config.Run.Headless = bool.Parse(headless);

        var ciEnabled = System.Environment.GetEnvironmentVariable("MCP_CI_ENABLED");
        if (!string.IsNullOrEmpty(ciEnabled)) config.CI.Enabled = bool.Parse(ciEnabled);

        var reportDir = System.Environment.GetEnvironmentVariable("MCP_TEST_REPORT_DIR");
        if (!string.IsNullOrEmpty(reportDir)) config.Reporting.ArtifactDir = reportDir;

        var webUiBaseUrl = System.Environment.GetEnvironmentVariable("MCP_TEST_WEB_UI_BASE_URL");
        if (!string.IsNullOrEmpty(webUiBaseUrl)) config.WebUiBaseUrl = webUiBaseUrl;

        var currentServer = System.Environment.GetEnvironmentVariable("MCP_TEST_CURRENT_SERVER");
        if (!string.IsNullOrEmpty(currentServer))
        {
            config.Current ??= new CurrentContext();
            config.Current.Server = currentServer;
        }

        var currentProject = System.Environment.GetEnvironmentVariable("MCP_TEST_CURRENT_PROJECT");
        if (!string.IsNullOrEmpty(currentProject))
        {
            config.Current ??= new CurrentContext();
            config.Current.Project = currentProject;
        }

        if (!string.IsNullOrEmpty(server) || !string.IsNullOrEmpty(token))
        {
            var defaultServer = config.Servers?.FirstOrDefault(s => s.Id == "default-server");
            if (defaultServer != null)
            {
                if (!string.IsNullOrEmpty(server)) defaultServer.Url = server;
                if (!string.IsNullOrEmpty(token)) defaultServer.ApiKey = token;
                if (!string.IsNullOrEmpty(apiKey) && string.IsNullOrEmpty(token)) defaultServer.ApiKey = apiKey;
            }
        }
    }
}
