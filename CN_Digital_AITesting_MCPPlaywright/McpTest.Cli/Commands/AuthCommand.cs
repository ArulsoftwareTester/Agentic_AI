using McpTest.Cli.Infrastructure;
using McpTest.Cli.Models;
using Newtonsoft.Json;
using System.Net.Http.Headers;

namespace McpTest.Cli.Commands;

public class AuthCommand
{
    private readonly ConfigManager _config;

    public AuthCommand()
    {
        _config = new ConfigManager();
    }

    public int Login(string server, string username, string password)
    {
        return LoginAsync(server, username, password, outputToken: false).GetAwaiter().GetResult();
    }

    public int Login(string server, string username, string password, bool outputToken)
    {
        return LoginAsync(server, username, password, outputToken).GetAwaiter().GetResult();
    }

    public async Task<int> LoginAsync(string server, string username, string password, bool outputToken = false)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(server))
            {
                Console.Error.WriteLine("Error: Server URL is required");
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

            _config.Server = server.TrimEnd('/');

            // Perform login and get token
            var token = await LoginAndGetTokenAsync(_config.Server, username, password);
            
            if (string.IsNullOrEmpty(token))
            {
                Console.Error.WriteLine("✗ Login failed. Invalid username or password.");
                // 确保失败时没有任何 stdout 输出
                return ExitCodes.Error;
            }
            
            // 验证token是否有效（不包含非ASCII字符或错误信息）
            if (!IsValidToken(token))
            {
                Console.Error.WriteLine("✗ Login failed. Invalid token received.");
                // 确保失败时没有任何 stdout 输出
                return ExitCodes.Error;
            }
            
            _config.ApiKey = token;
            _config.Save();
            
            var serverId = _config.CurrentConfig?.Current?.Server ?? "default-server";
            var credentialStore = new MultiServerCredentialStore();
            credentialStore.Save(serverId, token);
            
            if (outputToken)
            {
                Console.Out.WriteLine(token);
                Console.Out.Flush();
            }
            else
            {
                Console.WriteLine($"✓ Authenticated successfully.");
                Console.WriteLine($"  Server: {_config.Server}");
                Console.WriteLine($"  User: {username}");
                Console.WriteLine($"  Credentials saved to {_config.ConfigPath}");
                
                PrintCommandsList();
            }
            
            return ExitCodes.Success;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"✗ Error: {ex.Message}");
            // 确保失败时没有任何 stdout 输出
            return ExitCodes.Error;
        }
    }

    public static async Task<string> LoginAndGetTokenAsync(string server, string username, string password)
    {
        using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(30) };

        client.DefaultRequestHeaders.Add("Accept", "application/json, text/plain, */*");
        client.DefaultRequestHeaders.Add("Accept-Language", "zh-CN,zh;q=0.9,en;q=0.8");
        client.DefaultRequestHeaders.Add("Origin", server);
        client.DefaultRequestHeaders.Add("Referer", $"{server.TrimEnd('/')}/");

        // 优先使用独立的登录地址（解决 API 端口 ≠ Web 端口问题）
        // 环境变量 MCP_TEST_LOGIN_URL 可覆盖，例如 http://159.27.51.86
        var loginBaseUrl = System.Environment.GetEnvironmentVariable("MCP_TEST_LOGIN_URL");
        if (string.IsNullOrEmpty(loginBaseUrl))
        {
            loginBaseUrl = server;
        }
        var baseUrl = loginBaseUrl.TrimEnd('/');

        try
        {
            var url = $"{baseUrl}/User/Login?userName={Uri.EscapeDataString(username)}&password={Uri.EscapeDataString(password)}";

            var response = await client.PostAsync(url, null);
            var content = await response.Content.ReadAsStringAsync();

            if (response.IsSuccessStatusCode)
            {
                // 检查后端返回的 Tag 字段来判断是否登录成功
                // 后端响应结构: { "Tag": 1, "Message": "...", "Data": { "ApiToken": "..." } }
                // Tag=1 表示成功，Tag=0 表示失败
                try
                {
                    var genericResponse = Newtonsoft.Json.JsonConvert.DeserializeObject<dynamic>(content);
                    if (genericResponse?.Tag != null && genericResponse.Tag != 1)
                    {
                        // Tag != 1 表示登录失败
                        return string.Empty;
                    }
                }
                catch
                {
                    // JSON 解析失败，继续尝试提取 token
                }

                return ExtractToken(content);
            }

            return string.Empty;
        }
        catch
        {
            return string.Empty;
        }
    }
    
    private static string ExtractToken(string content)
    {
        if (string.IsNullOrEmpty(content))
        {
            return string.Empty;
        }
        
        // 检查响应内容是否包含错误信息（只检查值部分，不检查JSON字段名）
        var lowerContent = content.ToLower();
        
        // 检查是否包含错误指示符 ✗
        if (content.Contains("✗"))
        {
            return string.Empty;
        }
        
        // 检查是否包含错误消息（不区分大小写）
        if (lowerContent.Contains("failed") || lowerContent.Contains("error") || 
            lowerContent.Contains("invalid") || lowerContent.Contains("unauthorized") ||
            lowerContent.Contains("forbidden") || lowerContent.Contains("not found"))
        {
            return string.Empty;
        }
        
        try
        {
            var result = JsonConvert.DeserializeObject<LoginResponse>(content);
            if (result?.Data?.ApiToken != null)
            {
                return result.Data.ApiToken;
            }
            
            var apiResponse = JsonConvert.DeserializeObject<ApiResponse<LoginData>>(content);
            if (apiResponse?.Data?.ApiToken != null)
            {
                return apiResponse.Data.ApiToken;
            }
            
            var genericResponse = JsonConvert.DeserializeObject<dynamic>(content);
            if (genericResponse?.data != null)
            {
                if (genericResponse.data.apiToken != null)
                {
                    return genericResponse.data.apiToken.ToString();
                }
                if (genericResponse.data.ApiToken != null)
                {
                    return genericResponse.data.ApiToken.ToString();
                }
            }
        }
        catch
        {
        }
        
        if (content.Contains("\"ApiToken\"") || content.Contains("\"apiToken\""))
        {
            var tokenMatch = System.Text.RegularExpressions.Regex.Match(content, "\"(?:ApiToken|apiToken)\"\\s*:\\s*\"([^\"]+)\"");
            if (tokenMatch.Success)
            {
                return tokenMatch.Groups[1].Value;
            }
        }
        
        return string.Empty;
    }

    public int Login(string server, string apiKey)
    {
        // Backward compatibility - treat apiKey as password
        return LoginAsync(server, "intune", apiKey, false).GetAwaiter().GetResult();
    }

    public int Login(string server, string password, bool outputToken)
    {
        // Backward compatibility - treat second parameter as password
        return LoginAsync(server, "intune", password, outputToken).GetAwaiter().GetResult();
    }

    public int Status()
    {
        try
        {
            if (string.IsNullOrEmpty(_config.Server))
            {
                Console.WriteLine("Not authenticated. Run 'mcp-test auth login <server> <api-key>'");
                return ExitCodes.NotAuthenticated;
            }

            Console.WriteLine($"Server: {_config.Server}");
            Console.WriteLine($"API Key: {MaskApiKey(_config.ApiKey)}");
            
            var projectIdStr = _config.ProjectId.HasValue ? _config.ProjectId.Value.ToString() : "Not set";
            var envIdStr = _config.EnvironmentId.HasValue ? _config.EnvironmentId.Value.ToString() : "Not set";
            Console.WriteLine($"Default Project: {projectIdStr}");
            Console.WriteLine($"Default Environment: {envIdStr}");

            return ExitCodes.Success;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"✗ Error: {ex.Message}");
            return ExitCodes.Error;
        }
    }

    public int Logout()
    {
        try
        {
            _config.Clear();
            Console.WriteLine("✓ Logged out. Credentials removed.");
            return ExitCodes.Success;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"✗ Error: {ex.Message}");
            return ExitCodes.Error;
        }
    }

    private string MaskApiKey(string apiKey)
    {
        if (string.IsNullOrEmpty(apiKey))
            return "Not set";
        
        if (apiKey.Length <= 8)
            return "****";
        
        return apiKey[..8] + "***";
    }
    
    public static string MaskToken(string token)
    {
        if (string.IsNullOrEmpty(token))
            return string.Empty;
        
        if (token.Length <= 8)
            return "****";
        
        return token[..8] + "***";
    }

    private void PrintCommandsList()
    {
        Program.HandleCommandsCommand();
    }
    
    private bool IsValidToken(string token)
    {
        if (string.IsNullOrEmpty(token))
            return false;
        
        // 检查是否包含非ASCII字符
        foreach (char c in token)
        {
            if (c > 127)
                return false;
        }
        
        // 检查是否包含常见的错误字符或关键字
        if (token.Contains("✗") || token.Contains("✓") || 
            token.Contains("Login") || token.Contains("login") ||
            token.Contains("Token") || token.Contains("token") ||
            token.Contains("failed") || token.Contains("Failed") ||
            token.Contains("error") || token.Contains("Error") ||
            token.Contains("username") || token.Contains("password"))
        {
            return false;
        }
        
        // 检查token长度是否合理（至少10个字符）
        if (token.Length < 10)
            return false;
        
        return true;
    }
}
