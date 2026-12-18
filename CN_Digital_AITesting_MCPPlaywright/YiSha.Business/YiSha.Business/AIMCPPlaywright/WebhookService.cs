using System;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using Microsoft.Extensions.Logging;

namespace YiSha.Business.AIMCPPlaywright
{
    public class WebhookService
    {
        private readonly ILogger<WebhookService> _logger;
        private static readonly HttpClient _httpClient = new() { Timeout = TimeSpan.FromSeconds(10) };
        private static readonly int[] RetryDelays = { 5000, 15000, 45000 };

        public WebhookService(ILogger<WebhookService> logger)
        {
            _logger = logger;
        }

        public async Task SendWebhookAsync(string callbackUrl, string payload, string apiKeySecret)
        {
            var signature = GenerateSignature(payload, apiKeySecret);

            for (int attempt = 0; attempt <= RetryDelays.Length; attempt++)
            {
                try
                {
                    var request = new HttpRequestMessage(HttpMethod.Post, callbackUrl);
                    request.Content = new StringContent(payload, Encoding.UTF8, "application/json");
                    request.Headers.Add("X-MCP-Test-Signature", signature);

                    var response = await _httpClient.SendAsync(request);

                    if (response.IsSuccessStatusCode)
                    {
                        _logger.LogInformation("Webhook delivered successfully to {Url} on attempt {Attempt}", callbackUrl, attempt + 1);
                        return;
                    }

                    _logger.LogWarning("Webhook to {Url} returned {StatusCode} on attempt {Attempt}", callbackUrl, (int)response.StatusCode, attempt + 1);
                }
                catch (TaskCanceledException)
                {
                    _logger.LogWarning("Webhook to {Url} timed out on attempt {Attempt}", callbackUrl, attempt + 1);
                }
                catch (Exception ex)
                {
                    _logger.LogWarning(ex, "Webhook to {Url} failed on attempt {Attempt}", callbackUrl, attempt + 1);
                }

                if (attempt < RetryDelays.Length)
                {
                    await Task.Delay(RetryDelays[attempt]);
                }
            }

            _logger.LogError("Webhook delivery to {Url} failed after all retries", callbackUrl);
        }

        public static string GenerateSignature(string payload, string secret)
        {
            using var hmac = new HMACSHA256(Encoding.UTF8.GetBytes(secret));
            var hash = hmac.ComputeHash(Encoding.UTF8.GetBytes(payload));
            return Convert.ToHexString(hash).ToLowerInvariant();
        }
    }
}
