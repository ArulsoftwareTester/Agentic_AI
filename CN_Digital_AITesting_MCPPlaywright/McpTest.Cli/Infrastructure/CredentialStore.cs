using Newtonsoft.Json;

namespace McpTest.Cli.Infrastructure;

public class CredentialStore
{
    private static readonly string CredentialsDir =
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".mcp-test");

    private static readonly string CredentialsPath =
        Path.Combine(CredentialsDir, "credentials");

    public void Save(string serverUrl, string apiKey)
    {
        Directory.CreateDirectory(CredentialsDir);

        var lines = new List<string>
        {
            $"server={serverUrl}",
            $"api_key={apiKey}",
            $"saved_at={DateTime.UtcNow:O}"
        };
        File.WriteAllLines(CredentialsPath, lines);
    }

    public (string ServerUrl, string ApiKey) Load()
    {
        if (!File.Exists(CredentialsPath))
            return (null, null);

        var lines = File.ReadAllLines(CredentialsPath);
        string server = null, apiKey = null;

        foreach (var line in lines)
        {
            var parts = line.Split('=', 2);
            if (parts.Length != 2) continue;

            switch (parts[0].Trim())
            {
                case "server": server = parts[1].Trim(); break;
                case "api_key": apiKey = parts[1].Trim(); break;
            }
        }

        return (server, apiKey);
    }

    public void Clear()
    {
        if (File.Exists(CredentialsPath))
            File.Delete(CredentialsPath);
    }

    public static string MaskApiKey(string apiKey)
    {
        if (string.IsNullOrEmpty(apiKey) || apiKey.Length < 12)
            return "***";
        return apiKey.Substring(0, 11) + "***";
    }
}

/// <summary>
/// 多服务器凭证存储：JSON 格式按 serverId 隔离存储 token
/// </summary>
public class MultiServerCredentialStore
{
    private static readonly string CredentialsDir =
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".mcp-test");

    private static readonly string CredentialsPath =
        Path.Combine(CredentialsDir, "credentials.json");

    public void Save(string serverId, string token)
    {
        Directory.CreateDirectory(CredentialsDir);

        var data = LoadAll();
        data[serverId] = new ServerCredential
        {
            Token = token,
            SavedAt = DateTime.UtcNow.ToString("O")
        };

        var json = JsonConvert.SerializeObject(data, Formatting.Indented);
        File.WriteAllText(CredentialsPath, json);
    }

    public string Load(string serverId)
    {
        var data = LoadAll();
        return data.TryGetValue(serverId, out var cred) ? cred.Token : null;
    }

    public Dictionary<string, ServerCredential> LoadAll()
    {
        if (!File.Exists(CredentialsPath)) return new Dictionary<string, ServerCredential>();

        try
        {
            var json = File.ReadAllText(CredentialsPath);
            return JsonConvert.DeserializeObject<Dictionary<string, ServerCredential>>(json)
                ?? new Dictionary<string, ServerCredential>();
        }
        catch
        {
            return new Dictionary<string, ServerCredential>();
        }
    }

    public void Remove(string serverId)
    {
        var data = LoadAll();
        if (data.Remove(serverId))
        {
            var json = JsonConvert.SerializeObject(data, Formatting.Indented);
            File.WriteAllText(CredentialsPath, json);
        }
    }

    public void ClearAll()
    {
        if (File.Exists(CredentialsPath)) File.Delete(CredentialsPath);
    }
}

public class ServerCredential
{
    [JsonProperty("token")]
    public string Token { get; set; }

    [JsonProperty("savedAt")]
    public string SavedAt { get; set; }
}
