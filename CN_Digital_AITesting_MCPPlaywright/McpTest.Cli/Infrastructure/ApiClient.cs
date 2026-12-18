using McpTest.Cli.Models;
using Newtonsoft.Json;
using System.Net.Http.Headers;

namespace McpTest.Cli.Infrastructure;

public class ApiClient
{
    private readonly HttpClient _httpClient;
    private readonly ConfigManager _config;

    public ApiClient(ConfigManager config)
    {
        _config = config ?? throw new ArgumentNullException(nameof(config));

        var serverUrl = GetServerUrl(config);
        var apiKey = config.ApiKey;
        var timeout = config.Timeout;

        _httpClient = CreateHttpClient(serverUrl, apiKey, timeout);
    }

    /// <summary>
    /// 静态工厂：从服务器 URL 和 API Key 创建 ApiClient（多服务器场景使用）
    /// </summary>
    public static ApiClient Create(string serverUrl, string apiKey, int timeoutSeconds)
    {
        if (string.IsNullOrEmpty(serverUrl))
            throw new InvalidOperationException("Server URL is required.");

        var client = new ApiClient(serverUrl, apiKey, timeoutSeconds);
        return client;
    }

    private ApiClient(string serverUrl, string apiKey, int timeoutSeconds)
    {
        _config = null;
        _httpClient = CreateHttpClient(serverUrl, apiKey, timeoutSeconds);
    }

    private static HttpClient CreateHttpClient(string serverUrl, string apiKey, int timeoutSeconds)
    {
        var normalizedUrl = NormalizeServerUrl(serverUrl);
        if (!Uri.TryCreate(normalizedUrl, UriKind.Absolute, out var baseUri))
        {
            throw new InvalidOperationException($"Invalid server URL: {serverUrl}. Please provide a valid absolute URL.");
        }

        var handler = new HttpClientHandler
        {
            UseProxy = false,
            Proxy = null
        };

        var httpClient = new HttpClient(handler)
        {
            BaseAddress = baseUri,
            Timeout = TimeSpan.FromSeconds(timeoutSeconds > 0 ? timeoutSeconds : 600)
        };

        httpClient.DefaultRequestHeaders.Accept.Clear();
        httpClient.DefaultRequestHeaders.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
        httpClient.DefaultRequestHeaders.Accept.Add(new MediaTypeWithQualityHeaderValue("text/plain"));
        httpClient.DefaultRequestHeaders.Accept.Add(new MediaTypeWithQualityHeaderValue("application/*"));
        httpClient.DefaultRequestHeaders.Accept.Add(new MediaTypeWithQualityHeaderValue("*/*"));
        httpClient.DefaultRequestHeaders.UserAgent.Clear();
        httpClient.DefaultRequestHeaders.UserAgent.ParseAdd("curl/7.81.0");

        if (!string.IsNullOrEmpty(apiKey))
        {
            var cleanToken = CleanToken(apiKey);
            if (IsValidAsciiToken(cleanToken))
            {
                httpClient.DefaultRequestHeaders.Authorization =
                    new AuthenticationHeaderValue("Bearer", cleanToken);
                httpClient.DefaultRequestHeaders.Add("ApiToken", cleanToken);
            }
        }

        return httpClient;
    }

    private static string NormalizeServerUrl(string serverUrl)
    {
        if (string.IsNullOrEmpty(serverUrl)) return serverUrl;

        var server = serverUrl.TrimEnd('/');

        if (!server.StartsWith("http://", StringComparison.OrdinalIgnoreCase) &&
            !server.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
        {
            server = "http://" + server;
        }

        return server;
    }

    private string GetServerUrl(ConfigManager config)
    {
        if (!string.IsNullOrEmpty(config.Server))
        {
            return NormalizeServerUrl(config.Server);
        }

        throw new InvalidOperationException("Server URL is not configured. Run 'mcp-test auth login' first.");
    }

    private static string CleanToken(string token)
    {
        if (string.IsNullOrEmpty(token))
            return token;

        return new string(token.Where(c => c <= 127 && !char.IsControl(c)).ToArray()).Trim();
    }

    private static bool IsValidAsciiToken(string token)
    {
        if (string.IsNullOrEmpty(token))
            return false;

        foreach (char c in token)
        {
            if (c > 127)
                return false;
        }

        if (token.Contains("✗") || token.Contains("✓") || token.Contains("Login") || token.Contains("Token"))
            return false;

        return true;
    }

    public async Task<ApiResponse<List<CliProjectModel>>> GetProjectsAsync()
    {
        var response = await _httpClient.GetAsync("/Cli/Projects");
        return await HandleResponse<List<CliProjectModel>>(response);
    }

    public async Task<ApiResponse<List<CliModuleModel>>> GetModulesAsync(long projectId)
    {
        var response = await _httpClient.GetAsync($"/Cli/Modules?projectId={projectId}");
        return await HandleResponse<List<CliModuleModel>>(response);
    }

    public async Task<ApiResponse<List<CliEnvironmentModel>>> GetEnvironmentsAsync(long projectId)
    {
        var response = await _httpClient.GetAsync($"/Cli/Environments?projectId={projectId}");
        return await HandleResponse<List<CliEnvironmentModel>>(response);
    }

    public async Task<ApiResponse<List<CliSuiteModel>>> GetSuitesAsync(long projectId)
    {
        var response = await _httpClient.GetAsync($"/Cli/Suites?projectId={projectId}");
        return await HandleResponse<List<CliSuiteModel>>(response);
    }

    public async Task<ApiResponse<CliTriggerRunResponse>> TriggerRunAsync(CliTriggerRunRequest request)
    {
        var content = new StringContent(
            JsonConvert.SerializeObject(request), 
            System.Text.Encoding.UTF8, 
            "application/json");
        
        var response = await _httpClient.PostAsync("/Cli/Run", content);
        return await HandleResponse<CliTriggerRunResponse>(response);
    }

    public async Task<ApiResponse<CliBatchStatusModel>> GetBatchStatusAsync(string batchRunId)
    {
        var response = await _httpClient.GetAsync($"/Cli/Run/{batchRunId}/Status");
        return await HandleResponse<CliBatchStatusModel>(response);
    }

    public async Task<ApiResponse<CliBatchResultModel>> GetBatchResultsAsync(string batchRunId)
    {
        var response = await _httpClient.GetAsync($"/Cli/Run/{batchRunId}/Results");
        return await HandleResponse<CliBatchResultModel>(response);
    }

    public async Task<ApiResponse<Dictionary<string, int>>> CancelRunAsync(string batchRunId)
    {
        var response = await _httpClient.PostAsync($"/Cli/Run/{batchRunId}/Cancel", null);
        return await HandleResponse<Dictionary<string, int>>(response);
    }

    private async Task<ApiResponse<T>> HandleResponse<T>(HttpResponseMessage response)
    {
        var content = await response.Content.ReadAsStringAsync();

        if ((int)response.StatusCode == 401)
            throw new UnauthorizedAccessException("Authentication failed. Check your API key.");

        if ((int)response.StatusCode == 403)
            throw new UnauthorizedAccessException("Permission denied.");

        if (!response.IsSuccessStatusCode)
            throw new HttpRequestException($"API request failed: HTTP {(int)response.StatusCode} - {content}");

        try
        {
            var result = JsonConvert.DeserializeObject<ApiResponse<T>>(content);
            return result;
        }
        catch (JsonException ex)
        {
            var preview = content?.Length > 500 ? content.Substring(0, 500) : content;
            throw new InvalidOperationException($"Failed to parse API response. Raw content: {preview}", ex);
        }
    }
}
