using McpTest.Cli.Commands;
using McpTest.Cli.Infrastructure;
using System.Linq;
using System.Text;

namespace McpTest.Cli;

class Program
{
    static async Task<int> Main(string[] args)
    {
        Console.CancelKeyPress += (_, e) =>
        {
            e.Cancel = true;
            Environment.Exit(ExitCodes.Interrupted);
        };

        // 设置控制台编码为 UTF-8，解决中文乱码问题
        Console.OutputEncoding = Encoding.UTF8;
        Console.InputEncoding = Encoding.UTF8;
        
        // 在 Windows 上设置代码页为 UTF-8 (65001)
        if (OperatingSystem.IsWindows())
        {
            try
            {
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo
                {
                    FileName = "chcp.com",
                    Arguments = "65001",
                    UseShellExecute = false,
                    CreateNoWindow = true
                })?.WaitForExit();
            }
            catch { }
        }

        if (args.Length == 0)
        {
            PrintHelp();
            return ExitCodes.Success;
        }

        var command = args[0].ToLowerInvariant();

        return command switch
        {
            "demo" => await HandleDemoCommand(args),
            "auth" => await Task.FromResult(HandleAuthCommand(args)),
            "servers" => await HandleServersCommand(args),
            "projects" => await HandleProjectsCommand(args),
            "modules" => await HandleModulesCommand(args),
            "suites" => await HandleSuitesCommand(args),
            "environments" => await HandleEnvironmentsCommand(args),
            "run" => await HandleRunCommand(args),
            "status" => await HandleStatusCommand(args),
            "results" => await HandleResultsCommand(args),
            "cancel" => await HandleCancelCommand(args),
            "report" => await HandleReportCommand(args),
            "open" => HandleOpenCommand(args),
            "commands" => HandleCommandsCommand(),
            "config" => HandleConfigCommand(args),
            "--help" or "-h" => HandleHelpCommand(),
            "--version" or "-v" => HandleVersionCommand(),
            _ => HandleUnknownCommand(command)
        };
    }

    private static async Task<int> HandleDemoCommand(string[] args)
    {
        var scenario = args.Length > 1 ? args[1] : "full";
        return await new DemoCommand().ExecuteAsync(scenario);
    }

    private static int HandleAuthCommand(string[] args)
    {
        if (args.Length < 2)
        {
            Console.Error.WriteLine("Usage: mcp-test auth <login|status|logout> [options]");
            return ExitCodes.InvalidArgs;
        }

        var subcommand = args[1].ToLowerInvariant();
        var authCommand = new AuthCommand();
        
        bool outputToken = args.Any(a => a == "--output-token" || a == "-t");
        
        if (subcommand == "login")
        {
            var loginArgs = args.Where(a => a != "--output-token" && a != "-t").ToArray();
            
            if (loginArgs.Length >= 5)
            {
                return authCommand.Login(loginArgs[2], loginArgs[3], loginArgs[4], outputToken);
            }
            else if (loginArgs.Length >= 4)
            {
                return authCommand.Login(loginArgs[2], loginArgs[3], outputToken);
            }
            else
            {
                return HandleMissingAuthArgs();
            }
        }
        else if (subcommand == "status")
        {
            return authCommand.Status();
        }
        else if (subcommand == "logout")
        {
            return authCommand.Logout();
        }
        else
        {
            return HandleUnknownSubcommand("auth", subcommand);
        }
    }

    private static int HandleMissingAuthArgs()
    {
        Console.Error.WriteLine("Usage: mcp-test auth login <server> <username> <password>");
        return ExitCodes.InvalidArgs;
    }

    private static async Task<int> HandleServersCommand(string[] args)
    {
        if (args.Length < 2)
        {
            Console.Error.WriteLine("Usage: mcp-test servers <list|select|show|add|remove|login> [options]");
            Console.Error.WriteLine("  servers list");
            Console.Error.WriteLine("  servers select <id> [--project <name/id>]");
            Console.Error.WriteLine("  servers show <id>");
            Console.Error.WriteLine("  servers add --id <id> --name <name> --url <url> [--description <desc>]");
            Console.Error.WriteLine("  servers remove <id>");
            Console.Error.WriteLine("  servers login <id> <username> <password> [--output-token]");
            return ExitCodes.InvalidArgs;
        }

        var subcommand = args[1].ToLowerInvariant();
        var serversCommand = new ServersCommand();
        bool outputToken = args.Any(a => a == "--output-token" || a == "-t");

        switch (subcommand)
        {
            case "list":
                return await serversCommand.ListAsync();

            case "select":
                if (args.Length < 3)
                {
                    Console.Error.WriteLine("Usage: mcp-test servers select <id> [--project <name/id>]");
                    return ExitCodes.InvalidArgs;
                }
                string selectProjectRef = null;
                for (int i = 3; i < args.Length; i++)
                {
                    if (args[i] == "--project" && i + 1 < args.Length)
                        selectProjectRef = args[++i];
                }
                return serversCommand.Select(args[2], selectProjectRef);

            case "show":
                if (args.Length < 3)
                {
                    Console.Error.WriteLine("Usage: mcp-test servers show <id>");
                    return ExitCodes.InvalidArgs;
                }
                return serversCommand.Show(args[2]);

            case "add":
                string addId = null, addName = null, addUrl = null, addDesc = null;
                for (int i = 2; i < args.Length; i++)
                {
                    switch (args[i])
                    {
                        case "--id" when i + 1 < args.Length: addId = args[++i]; break;
                        case "--name" when i + 1 < args.Length: addName = args[++i]; break;
                        case "--url" when i + 1 < args.Length: addUrl = args[++i]; break;
                        case "--description" when i + 1 < args.Length: addDesc = args[++i]; break;
                    }
                }
                return serversCommand.Add(addId, addName, addUrl, addDesc);

            case "remove":
                if (args.Length < 3)
                {
                    Console.Error.WriteLine("Usage: mcp-test servers remove <id>");
                    return ExitCodes.InvalidArgs;
                }
                return serversCommand.Remove(args[2]);

            case "login":
                if (args.Length < 5)
                {
                    Console.Error.WriteLine("Usage: mcp-test servers login <id> <username> <password> [--output-token]");
                    return ExitCodes.InvalidArgs;
                }
                return await serversCommand.LoginAsync(args[2], args[3], args[4], outputToken);

            default:
                return HandleUnknownSubcommand("servers", subcommand);
        }
    }

    private static async Task<int> HandleProjectsCommand(string[] args)
    {
        if (args.Length < 2)
        {
            Console.Error.WriteLine("Usage: mcp-test projects list [--server <id/name>]");
            return ExitCodes.InvalidArgs;
        }

        var subcommand = args[1].ToLowerInvariant();
        string serverRef = null;

        for (int i = 2; i < args.Length; i++)
        {
            if (args[i] == "--server" && i + 1 < args.Length)
                serverRef = args[++i];
        }

        return subcommand switch
        {
            "list" => await new ProjectsCommand().ListAsync(serverRef),
            _ => HandleUnknownSubcommand("projects", subcommand)
        };
    }

    private static async Task<int> HandleModulesCommand(string[] args)
    {
        long projectId = 0;
        string projectName = null;
        string serverRef = null;

        for (int i = 1; i < args.Length; i++)
        {
            if (args[i] == "--project" && i + 1 < args.Length)
            {
                var projectArg = args[++i];
                if (!long.TryParse(projectArg, out projectId))
                {
                    projectId = 0;
                    projectName = projectArg;
                }
            }
            else if (args[i] == "--server" && i + 1 < args.Length)
            {
                serverRef = args[++i];
            }
        }

        return await new ModulesCommand().ListAsync(projectId, projectName, serverRef);
    }

    private static async Task<int> HandleSuitesCommand(string[] args)
    {
        long projectId = 0;
        string projectName = null;
        string serverRef = null;

        for (int i = 1; i < args.Length; i++)
        {
            if (args[i] == "--project" && i + 1 < args.Length)
            {
                var projectArg = args[++i];
                if (!long.TryParse(projectArg, out projectId))
                {
                    projectId = 0;
                    projectName = projectArg;
                }
            }
            else if (args[i] == "--server" && i + 1 < args.Length)
            {
                serverRef = args[++i];
            }
        }

        return await new SuitesCommand().ListAsync(projectId, projectName, serverRef);
    }

    private static async Task<int> HandleEnvironmentsCommand(string[] args)
    {
        long projectId = 0;
        string projectName = null;
        string serverRef = null;

        for (int i = 1; i < args.Length; i++)
        {
            if (args[i] == "--project" && i + 1 < args.Length)
            {
                var projectArg = args[++i];
                if (!long.TryParse(projectArg, out projectId))
                {
                    projectId = 0;
                    projectName = projectArg;
                }
            }
            else if (args[i] == "--server" && i + 1 < args.Length)
            {
                serverRef = args[++i];
            }
        }

        return await new EnvironmentsCommand().ListAsync(projectId, projectName, serverRef);
    }

    private static int HandleOpenCommand(string[] args)
    {
        if (args.Length < 2)
        {
            Console.Error.WriteLine("Usage: mcp-test open <url>");
            return ExitCodes.InvalidArgs;
        }

        var url = args[1];
        try
        {
            if (!Uri.TryCreate(url, UriKind.Absolute, out _))
            {
                Console.Error.WriteLine("Invalid URL");
                return ExitCodes.InvalidArgs;
            }

            Console.WriteLine($"Opening: {url}");
            
            var psi = new System.Diagnostics.ProcessStartInfo
            {
                FileName = url,
                UseShellExecute = true
            };
            System.Diagnostics.Process.Start(psi);
            
            return ExitCodes.Success;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"Failed to open URL: {ex.Message}");
            return ExitCodes.Error;
        }
    }

    public static int HandleCommandsCommand()
        {
            Console.WriteLine("╔══════════════════════════════════════════════════════════════════════════╗");
            Console.WriteLine("║                        MCP Test CLI 命令参考                            ║");
            Console.WriteLine("╚══════════════════════════════════════════════════════════════════════════╝");
            Console.WriteLine();
            
            var commands = new[]
            {
                new { Category = "🔐 认证管理", Commands = new[]
                {
                    ("auth login <server> <user> <pwd>", "使用用户名密码登录测试平台"),
                    ("auth login <server> <user> <pwd> --output-token", "登录并仅输出token，用于CI/CD环境"),
                    ("auth status", "查看当前认证状态"),
                    ("auth logout", "清除本地认证凭证")
                }},
                new { Category = "📋 项目管理", Commands = new[]
                {
                    ("projects list", "列出所有可用项目（支持名称和ID）"),
                    ("modules list --project <id/name>", "列出指定项目下的测试模块"),
                    ("suites list --project <id/name>", "列出指定项目下的测试套件"),
                    ("environments list --project <id>", "列出指定项目下的测试环境")
                }},
                new { Category = "▶️ 测试执行", Commands = new[]
                {
                    ("run --project <id/name>", "触发批量测试"),
                    ("run --project <id/name> --modules <mod1,mod2>", "指定模块执行测试（逗号分隔）"),
                    ("run --project <id/name> --suite <id>", "指定套件执行测试"),
                    ("run --project <id/name> --testcases <id1,id2>", "指定测试用例执行"),
                    ("run --project <id/name> --environment <id>", "指定测试环境"),
                    ("run --project <id/name> --ci", "CI模式执行(无头+等待+报告)"),
                    ("run --project <id/name> --wait", "等待测试完成后退出"),
                    ("run --project <id/name> --timeout <sec>", "设置超时时间（秒）"),
                    ("run --config <path>", "使用指定配置文件"),
                    ("cancel <batchRunId>", "取消正在运行的测试"),
                    ("cancel <batchRunId> --force", "强制取消（不确认）")
                }},
                new { Category = "📊 结果与报告", Commands = new[]
                {
                    ("status <batchRunId>", "查看测试运行状态"),
                    ("results <batchRunId>", "获取详细测试结果列表"),
                    ("report <batchRunId>", "生成测试报告（默认JSON格式）"),
                    ("report <batchRunId> --format html", "生成HTML格式报告（推荐，点击链接直接打开）"),
                    ("report <batchRunId> --format junit", "生成JUnit格式报告"),
                    ("report <batchRunId> --format summary", "生成汇总报告"),
                    ("report <batchRunId> --output <path>", "指定报告输出路径"),
                    ("open <url>", "在浏览器中打开链接"),
                    ("open <url> --browser <name>", "指定浏览器打开链接")
                }},
                new { Category = "⚙️ 配置管理", Commands = new[]
                {
                    ("config init [path]", "初始化项目配置文件"),
                    ("config show", "显示当前配置（合并配置文件和环境变量）"),
                    ("config validate", "验证配置文件格式"),
                    ("commands", "显示此命令列表"),
                    ("--help", "显示帮助信息"),
                    ("--version", "显示版本信息")
                }}
            };

            foreach (var group in commands)
            {
                Console.WriteLine($"┌──────────────────────────────────────────────────────────────────────────┐");
                Console.WriteLine($"│ {group.Category}");
                Console.WriteLine($"├──────────────────────────────────────────────────────────────────────────┤");
                foreach (var (cmd, desc) in group.Commands)
                {
                    Console.WriteLine($"│  {cmd,-50} {desc}");
                }
                Console.WriteLine($"└──────────────────────────────────────────────────────────────────────────┘");
                Console.WriteLine();
            }

            Console.WriteLine("╔══════════════════════════════════════════════════════════════════════════╗");
            Console.WriteLine("║                        常用操作指令示例                                  ║");
            Console.WriteLine("╚══════════════════════════════════════════════════════════════════════════╝");
            Console.WriteLine();
            
            var examples = new[]
            {
                new { Scenario = "📝 开发环境日常测试", Commands = new[]
                {
                    "1. 登录:   mcp-test auth login http://159.27.51.86 intune 123456",
                    "2. 查看项目: mcp-test projects list",
                    "3. 查看模块: mcp-test modules list --project OneForma",
                    "4. 运行测试: mcp-test run --project OneForma --modules PMPAPC",
                    "5. 查看结果: mcp-test results <batchRunId>",
                    "6. 生成报告: mcp-test report <batchRunId> --format summary"
                }},
                new { Scenario = "🔄 CI/CD流水线集成", Commands = new[]
                {
                    "1. 登录并获取token:",
                    "   MCP_TEST_TOKEN=$(mcp-test auth login http://159.27.51.86 intune 123456 --output-token)",
                    "2. 设置环境变量:",
                    "   export MCP_TEST_TOKEN=$MCP_TEST_TOKEN",
                    "3. 执行测试:",
                    "   mcp-test run --project OneForma --modules PMPAPC --ci"
                }},
                new { Scenario = "🔍 故障排查", Commands = new[]
                {
                    "1. 检查配置: mcp-test config show",
                    "2. 检查认证: mcp-test auth status",
                    "3. 查看项目: mcp-test projects list",
                    "4. 查看模块: mcp-test modules list --project OneForma",
                    "5. 打开详情: mcp-test open http://159.27.51.86/suite/Detail/<testCaseId>?"
                }}
            };

            foreach (var example in examples)
            {
                Console.WriteLine($"【{example.Scenario}】");
                foreach (var cmd in example.Commands)
                {
                    Console.WriteLine($"   {cmd}");
                }
                Console.WriteLine();
            }

            Console.WriteLine("╔══════════════════════════════════════════════════════════════════════════╗");
            Console.WriteLine("║                        配置文件示例                                      ║");
            Console.WriteLine("╚══════════════════════════════════════════════════════════════════════════╝");
            Console.WriteLine();
            Console.WriteLine("创建 .mcp-test.yml 配置文件:");
            Console.WriteLine();
            Console.WriteLine(@"server: http://159.27.51.86");
            Console.WriteLine(@"apiKey: your-api-key-here");
            Console.WriteLine(@"project: OneForma");
            Console.WriteLine(@"run:");
            Console.WriteLine(@"  timeout: 600");
            Console.WriteLine(@"  modules:");
            Console.WriteLine(@"    - PMPAPC");
            Console.WriteLine(@"    - UserAuth");
            Console.WriteLine(@"ci:");
            Console.WriteLine(@"  enabled: true");
            Console.WriteLine(@"  blockPipeline: false");
            Console.WriteLine();

            return ExitCodes.Success;
        }

        private static async Task<int> HandleRunCommand(string[] args)
        {
            long projectId = 0;
            string projectName = null;
            string modules = null;
            string suiteId = null;
            string testCaseIds = null;
            long environmentId = 0;
            bool wait = false;
            bool noWait = false;
            int timeout = 0;
            string callbackUrl = null;
            string configPath = null;
            bool headless = false;
            bool ciMode = false;
            string serverRef = null;
            bool allServers = false;
            bool allProjects = false;
            string projects = null;

            for (int i = 1; i < args.Length; i++)
            {
                switch (args[i])
                {
                    case "--project" when i + 1 < args.Length:
                        var projectArg = args[++i];
                        if (long.TryParse(projectArg, out projectId))
                        {
                            projectName = null;
                        }
                        else
                        {
                            projectId = 0;
                            projectName = projectArg;
                        }
                        break;
                    case "--projects":
                        {
                            var projectsBuilder = new List<string>();
                            for (int j = i + 1; j < args.Length; j++)
                            {
                                if (args[j].StartsWith("--"))
                                    break;
                                projectsBuilder.Add(args[j]);
                            }
                            projects = string.Join(" ", projectsBuilder.Select(p => p.Trim('"', '\'')));
                            i += projectsBuilder.Count;
                            break;
                        }
                    case "--modules":
                        {
                            var modulesBuilder = new List<string>();
                            for (int j = i + 1; j < args.Length; j++)
                            {
                                if (args[j].StartsWith("--"))
                                    break;
                                modulesBuilder.Add(args[j]);
                            }
                            modules = string.Join(" ", modulesBuilder.Select(m => m.Trim('"', '\'')));
                            i += modulesBuilder.Count;
                            break;
                        }
                    case "--suite" when i + 1 < args.Length:
                        suiteId = args[++i];
                        break;
                    case "--testcases" when i + 1 < args.Length:
                        testCaseIds = args[++i];
                        break;
                    case "--environment" when i + 1 < args.Length:
                        if (!long.TryParse(args[++i], out environmentId))
                            return HandleInvalidLongArg("--environment");
                        break;
                    case "--wait":
                        wait = true;
                        break;
                    case "--no-wait":
                        noWait = true;
                        break;
                    case "--timeout" when i + 1 < args.Length:
                        if (!int.TryParse(args[++i], out timeout))
                            return HandleInvalidIntArg("--timeout");
                        break;
                    case "--callback-url" when i + 1 < args.Length:
                        callbackUrl = args[++i];
                        break;
                    case "--config" when i + 1 < args.Length:
                        configPath = args[++i];
                        break;
                    case "--headless":
                        headless = true;
                        break;
                    case "--server" when i + 1 < args.Length:
                        serverRef = args[++i];
                        break;
                    case "--all-servers":
                        allServers = true;
                        break;
                    case "--all-projects":
                        allProjects = true;
                        break;
                    case "--ci":
                        ciMode = true;
                        headless = true;
                        wait = true;
                        break;
                }
            }

            if (noWait)
                wait = false;

            return await new RunCommand().ExecuteAsync(projectId, modules, suiteId, testCaseIds,
                environmentId, wait, timeout, callbackUrl, configPath, headless, ciMode, projectName,
                serverRef, allServers, allProjects, projects);
        }

    private static async Task<int> HandleStatusCommand(string[] args)
        {
            if (args.Length < 2)
            {
                Console.Error.WriteLine("Usage: mcp-test status <batchRunId> [--server <id/name>]");
                return ExitCodes.InvalidArgs;
            }

            string batchRunId = args[1];
            string serverRef = null;

            for (int i = 2; i < args.Length; i++)
            {
                if (args[i] == "--server" && i + 1 < args.Length)
                    serverRef = args[++i];
            }

            return await new StatusCommand().ExecuteAsync(batchRunId, serverRef);
        }

        private static async Task<int> HandleResultsCommand(string[] args)
        {
            if (args.Length < 2)
            {
                Console.Error.WriteLine("Usage: mcp-test results <batchRunId> [--server <id/name>]");
                return ExitCodes.InvalidArgs;
            }

            string batchRunId = args[1];
            string serverRef = null;

            for (int i = 2; i < args.Length; i++)
            {
                if (args[i] == "--server" && i + 1 < args.Length)
                    serverRef = args[++i];
            }

            return await new ResultsCommand().ExecuteAsync(batchRunId, serverRef);
        }

        private static async Task<int> HandleCancelCommand(string[] args)
        {
            if (args.Length < 2)
            {
                Console.Error.WriteLine("Usage: mcp-test cancel <batchRunId> [--force] [--server <id/name>]");
                return ExitCodes.InvalidArgs;
            }

            string batchRunId = args[1];
            bool force = args.Any(a => a == "--force");
            string serverRef = null;

            for (int i = 2; i < args.Length; i++)
            {
                if (args[i] == "--server" && i + 1 < args.Length)
                    serverRef = args[++i];
            }

            return await new CancelCommand().ExecuteAsync(batchRunId, force, serverRef);
        }

        private static async Task<int> HandleReportCommand(string[] args)
        {
            if (args.Length < 2)
            {
                Console.Error.WriteLine("Usage: mcp-test report <batchRunId> [--format <format>] [--output <path>] [--server <id/name>]");
                return ExitCodes.InvalidArgs;
            }

            string batchRunId = args[1];
            string format = null;
            string output = null;
            string serverRef = null;

            for (int i = 2; i < args.Length; i++)
            {
                switch (args[i])
                {
                    case "--format" when i + 1 < args.Length:
                        format = args[++i];
                        break;
                    case "--output" when i + 1 < args.Length:
                        output = args[++i];
                        break;
                    case "--server" when i + 1 < args.Length:
                        serverRef = args[++i];
                        break;
                }
            }

            return await new ReportCommand().ExecuteAsync(batchRunId, format, output, serverRef);
        }

        private static int HandleConfigCommand(string[] args)
        {
            if (args.Length < 2)
            {
                Console.Error.WriteLine("Usage: mcp-test config <init|show> [path]");
                return ExitCodes.InvalidArgs;
            }

            var subcommand = args[1].ToLowerInvariant();
            var configManager = new ConfigManager();

            switch (subcommand)
            {
                case "init":
                    string path = args.Length > 2 ? args[2] : ".mcp-test.yml";
                    configManager.InitProjectConfig(path);
                    Console.WriteLine($"✓ Created config file: {path}");
                    return ExitCodes.Success;
                
                case "show":
                    var config = configManager.CurrentConfig;
                    Console.WriteLine("Current configuration:");
                    Console.WriteLine($"  Server: {config.Server}");
                    Console.WriteLine($"  Project: {config.Project}");
                    Console.WriteLine($"  Environment: {config.Environment}");
                    Console.WriteLine($"  API Key set: {!string.IsNullOrEmpty(config.ApiKey)}");
                    Console.WriteLine($"  Timeout: {config.Run.Timeout}s");
                    Console.WriteLine($"  Headless: {config.Run.Headless}");
                    Console.WriteLine($"  CI Mode: {config.CI.Enabled}");
                    return ExitCodes.Success;
                
                default:
                    return HandleUnknownSubcommand("config", subcommand);
            }
        }

        private static int HandleHelpCommand()
        {
            PrintHelp();
            return ExitCodes.Success;
        }

        private static int HandleVersionCommand()
        {
            Console.WriteLine($"mcp-test v1.0.0");
            return ExitCodes.Success;
        }

        private static int HandleUnknownCommand(string command)
        {
            Console.Error.WriteLine($"Unknown command: {command}");
            Console.Error.WriteLine("Run 'mcp-test --help' for usage information.");
            return ExitCodes.InvalidArgs;
        }

        private static int HandleUnknownSubcommand(string command, string subcommand)
        {
            Console.Error.WriteLine($"Unknown subcommand: {command} {subcommand}");
            return ExitCodes.InvalidArgs;
        }

        private static int HandleInvalidLongArg(string arg)
        {
            Console.Error.WriteLine($"Invalid value for {arg}");
            return ExitCodes.InvalidArgs;
        }

        private static int HandleInvalidIntArg(string arg)
        {
            Console.Error.WriteLine($"Invalid value for {arg}");
            return ExitCodes.InvalidArgs;
        }

        private static void PrintHelp()
        {
            Console.WriteLine("╔══════════════════════════════════════════════════════════════════════════╗");
            Console.WriteLine("║                    MCP Test CLI - AI测试平台CI/CD集成工具               ║");
            Console.WriteLine("╚══════════════════════════════════════════════════════════════════════════╝");
            Console.WriteLine();
            Console.WriteLine("╭──────────────────────────────────────────────────────────────────────────╮");
            Console.WriteLine("│  🚀 CI/CD 快速入口                                                     │");
            Console.WriteLine("│  ┌──────────────────────────────────────────────────────────────────┐  │");
            Console.WriteLine("│  │  mcp-test auth login <server> <user> <pwd> --output-token       │  │");
            Console.WriteLine("│  │  mcp-test run --project <name> --modules <mod1,mod2> --ci       │  │");
            Console.WriteLine("│  │  mcp-test status <batchId>                                      │  │");
            Console.WriteLine("│  │  mcp-test report <batchId> --format junit                       │  │");
            Console.WriteLine("│  └──────────────────────────────────────────────────────────────────┘  │");
            Console.WriteLine("╰──────────────────────────────────────────────────────────────────────────╯");
            Console.WriteLine();
            Console.WriteLine("使用方法: mcp-test <command> [options]");
            Console.WriteLine();
            Console.WriteLine("┌──────────────────────────────────────────────────────────────────────────┐");
            Console.WriteLine("│                          🔐 认证管理                                    │");
            Console.WriteLine("├──────────────────────────────────────────────────────────────────────────┤");
            Console.WriteLine("│  auth login <server> <user> <pwd>    使用用户名密码登录                  │");
            Console.WriteLine("│    --output-token, -t                仅输出token(CI/CD专用)             │");
            Console.WriteLine("│  auth status                         查看当前认证状态                    │");
            Console.WriteLine("│  auth logout                         清除本地凭证                        │");
            Console.WriteLine("└──────────────────────────────────────────────────────────────────────────┘");
            Console.WriteLine();
            Console.WriteLine("┌──────────────────────────────────────────────────────────────────────────┐");
            Console.WriteLine("│                          📋 项目与模块                                  │");
            Console.WriteLine("├──────────────────────────────────────────────────────────────────────────┤");
            Console.WriteLine("│  projects list [--server <id>]       列出所有可用项目                    │");
            Console.WriteLine("│  modules list --project <id/name>    列出项目下的测试模块               │");
            Console.WriteLine("│    [--server <id>]                                                          │");
            Console.WriteLine("│  suites list --project <id/name>     列出项目下的测试套件               │");
            Console.WriteLine("│    [--server <id>]                                                          │");
            Console.WriteLine("│  environments list --project <id>    列出项目下的环境                   │");
            Console.WriteLine("│    [--server <id>]                                                          │");
            Console.WriteLine("└──────────────────────────────────────────────────────────────────────────┘");
            Console.WriteLine();
            Console.WriteLine("┌──────────────────────────────────────────────────────────────────────────┐");
            Console.WriteLine("│                          🖥️  多服务器管理                                │");
            Console.WriteLine("├──────────────────────────────────────────────────────────────────────────┤");
            Console.WriteLine("│  servers list                        列出所有配置的服务器              │");
            Console.WriteLine("│  servers select <id> [--project X]   切换当前服务器和项目              │");
            Console.WriteLine("│  servers show <id>                   显示服务器详细配置               │");
            Console.WriteLine("│  servers add --id <id> --name <name> 添加新服务器                      │");
            Console.WriteLine("│    --url <url> [--description <desc>]                                      │");
            Console.WriteLine("│  servers remove <id>                 删除服务器配置                    │");
            Console.WriteLine("│  servers login <id> <user> <pwd>     对指定服务器登录认证              │");
            Console.WriteLine("│    [--output-token]                                                         │");
            Console.WriteLine("└──────────────────────────────────────────────────────────────────────────┘");
            Console.WriteLine();
            Console.WriteLine("┌──────────────────────────────────────────────────────────────────────────┐");
            Console.WriteLine("│                          ▶️  测试执行 (CI/CD核心)                       │");
            Console.WriteLine("├──────────────────────────────────────────────────────────────────────────┤");
            Console.WriteLine("│  run                                 触发批量测试                       │");
            Console.WriteLine("│    --project <id/name>               项目ID或可读名称                   │");
            Console.WriteLine("│    --modules <names>                 模块名称(逗号分隔)                  │");
            Console.WriteLine("│    --suite <id>                      指定测试套件                       │");
            Console.WriteLine("│    --testcases <ids>                 指定测试用例ID(逗号分隔)            │");
            Console.WriteLine("│    --environment <id>                指定测试环境                       │");
            Console.WriteLine("│    --server <id/name>                指定服务器(多服务器场景)            │");
            Console.WriteLine("│    --all-servers                     对所有服务器执行测试               │");
            Console.WriteLine("│    --wait                            等待测试完成后返回                  │");
            Console.WriteLine("│    --timeout <seconds>               超时时间(默认: 600秒)              │");
            Console.WriteLine("│    --config <path>                   指定YAML配置文件                   │");
            Console.WriteLine("│    --headless                        无头模式运行                       │");
            Console.WriteLine("│    --ci                              ★ CI模式(自动配置CI参数)            │");
            Console.WriteLine("│                                      等价于: --headless --wait         │");
            Console.WriteLine("└──────────────────────────────────────────────────────────────────────────┘");
            Console.WriteLine();
            Console.WriteLine("┌──────────────────────────────────────────────────────────────────────────┐");
            Console.WriteLine("│                          📊 结果与报告                                  │");
            Console.WriteLine("├──────────────────────────────────────────────────────────────────────────┤");
            Console.WriteLine("│  status <batchRunId>                 查看测试运行状态                   │");
            Console.WriteLine("│    [--server <id/name>]                                                    │");
            Console.WriteLine("│  results <batchRunId>                获取详细测试结果(含失败详情)        │");
            Console.WriteLine("│    [--server <id/name>]                                                    │");
            Console.WriteLine("│  report <batchRunId>                 生成测试报告                       │");
            Console.WriteLine("│    --format <junit|summary|html>     指定报告格式                       │");
            Console.WriteLine("│    --output <path>                   报告输出路径                       │");
            Console.WriteLine("│    [--server <id/name>]                                                    │");
            Console.WriteLine("│  open <url>                          在浏览器中打开链接                  │");
            Console.WriteLine("└──────────────────────────────────────────────────────────────────────────┘");
            Console.WriteLine();
            Console.WriteLine("┌──────────────────────────────────────────────────────────────────────────┐");
            Console.WriteLine("│                          ⚙️  配置管理                                    │");
            Console.WriteLine("├──────────────────────────────────────────────────────────────────────────┤");
            Console.WriteLine("│  config init [path]                  初始化项目配置文件                  │");
            Console.WriteLine("│  config show                         显示当前配置状态                    │");
            Console.WriteLine("│  commands                            列出所有命令及详细说明              │");
            Console.WriteLine("└──────────────────────────────────────────────────────────────────────────┘");
            Console.WriteLine();
            Console.WriteLine("┌──────────────────────────────────────────────────────────────────────────┐");
            Console.WriteLine("│                          ❌ 取消操作                                    │");
            Console.WriteLine("├──────────────────────────────────────────────────────────────────────────┤");
            Console.WriteLine("│  cancel <batchRunId>                 取消正在运行的测试                  │");
            Console.WriteLine("│    --force                           强制取消(跳过确认)                 │");
            Console.WriteLine("└──────────────────────────────────────────────────────────────────────────┘");
            Console.WriteLine();
            Console.WriteLine("╭──────────────────────────────────────────────────────────────────────────╮");
            Console.WriteLine("│  🔧 配置文件示例 (.mcp-test.yml)                                        │");
            Console.WriteLine("╰──────────────────────────────────────────────────────────────────────────╯");
            Console.WriteLine("  server: http://159.27.51.86     # 测试平台地址");
            Console.WriteLine("  project: OneForma                    # 项目名称或ID");
            Console.WriteLine("  apiKey: ${MCP_TEST_TOKEN}            # 支持环境变量");
            Console.WriteLine("  run:");
            Console.WriteLine("    timeout: 600                       # 超时时间(秒)");
            Console.WriteLine("    modules:                           # 默认测试模块列表");
            Console.WriteLine("      - PMPAPC");
            Console.WriteLine("      - UserAuth");
            Console.WriteLine("    headless: true                     # 无头模式");
            Console.WriteLine("  reporting:");
            Console.WriteLine("    formats: [junit, summary]          # 报告格式");
            Console.WriteLine("    artifactDir: ./test-results        # 报告输出目录");
            Console.WriteLine("  ci:");
            Console.WriteLine("    enabled: true                      # 启用CI模式");
            Console.WriteLine("    blockPipeline: true                # 失败时阻塞流水线");
            Console.WriteLine("    failThreshold: 0                   # 允许失败阈值");
            Console.WriteLine();
            Console.WriteLine("╭──────────────────────────────────────────────────────────────────────────╮");
            Console.WriteLine("│  📋 环境变量列表                                                        │");
            Console.WriteLine("╰──────────────────────────────────────────────────────────────────────────╯");
            Console.WriteLine("  MCP_TEST_SERVER      测试平台地址");
            Console.WriteLine("  MCP_TEST_TOKEN       认证Token");
            Console.WriteLine("  MCP_TEST_PROJECT     默认项目ID或名称");
            Console.WriteLine("  MCP_TEST_ENVIRONMENT 默认环境ID");
            Console.WriteLine("  MCP_TEST_TIMEOUT     默认超时时间(秒)");
            Console.WriteLine("  MCP_CI_ENABLED       是否启用CI模式");
            Console.WriteLine();
            Console.WriteLine("╭──────────────────────────────────────────────────────────────────────────╮");
            Console.WriteLine("│  🆘 常见问题 Troubleshooting                                            │");
            Console.WriteLine("╰──────────────────────────────────────────────────────────────────────────╯");
            Console.WriteLine("  • 认证失败: mcp-test auth status 检查凭证状态");
            Console.WriteLine("  • 测试失败: mcp-test results <batchId> 查看失败详情");
            Console.WriteLine("  • 查看报告: mcp-test report <batchId> --format html");
            Console.WriteLine("  • 打开链接: mcp-test open <url> 在浏览器中查看");
            Console.WriteLine("  • 找不到项目: mcp-test projects list 查看可用项目");
            Console.WriteLine();
            Console.WriteLine("版本: v1.0.0");
            Console.WriteLine("──────────────────────────────────────────────────────────────────────────");
        }
    }
