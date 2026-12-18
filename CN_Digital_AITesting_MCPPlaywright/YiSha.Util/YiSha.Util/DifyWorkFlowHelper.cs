using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NPOI.POIFS.FileSystem;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace YiSha.Util
{
    /// <summary>
    /// 
    /// </summary>
    public class DifyWorkFlowHelper
    {
        private static readonly HttpClient _sharedClient = new HttpClient
        {
            Timeout = System.Threading.Timeout.InfiniteTimeSpan
        };

        private string BaseUrl = string.Empty;
        private string apiKey = string.Empty;

        public DifyWorkFlowHelper(string Url, string ApiKey)
        {
            BaseUrl = Url;
            apiKey = ApiKey;
        }

        private const int StreamingPreviewMaxBytes = 8192;

        /// <summary>
        /// 调用 Dify 工作流。blocking 模式等待完整响应；streaming 模式仅等待接单（响应头 + 首包预览）后立即返回，不等待全流程结束。
        /// </summary>
        public async Task<(string Status, string ResponseStr)> CallWorkFlow(DefyTestCaseWorkFlowRequest PostData, int timeoutSeconds = 30)
        {
            if (IsStreamingMode(PostData))
            {
                return await CallWorkFlowStreamingSubmitAsync(PostData, timeoutSeconds);
            }

            return await CallWorkFlowBlockingAsync(PostData);
        }

        private static bool IsStreamingMode(DefyTestCaseWorkFlowRequest postData)
        {
            return string.Equals(postData?.response_mode, "streaming", StringComparison.OrdinalIgnoreCase);
        }

        private async Task<(string Status, string ResponseStr)> CallWorkFlowBlockingAsync(DefyTestCaseWorkFlowRequest postData)
        {
            return await CallWorkFlowWithNoTimeLimit(postData);
        }

        /// <summary>
        /// streaming 提交：确认 HTTP 成功并读取少量首包后断开，工作流在 Dify/MCP 侧继续执行。
        /// </summary>
        private async Task<(string Status, string ResponseStr)> CallWorkFlowStreamingSubmitAsync(DefyTestCaseWorkFlowRequest postData, int handshakeTimeoutSeconds)
        {
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(handshakeTimeoutSeconds));
            using var request = CreateWorkFlowRequest(postData);

            try
            {
                using var response = await _sharedClient.SendAsync(
                    request,
                    HttpCompletionOption.ResponseHeadersRead,
                    cts.Token).ConfigureAwait(false);

                var statusCode = response.StatusCode;
                var status = statusCode.ToString();

                if (!response.IsSuccessStatusCode)
                {
                    var errorBody = await response.Content.ReadAsStringAsync(cts.Token).ConfigureAwait(false);
                    return (status, errorBody);
                }

                var preview = await ReadStreamingPreviewAsync(response.Content, cts.Token).ConfigureAwait(false);
                var responseStr = string.IsNullOrEmpty(preview)
                    ? "{\"submitted\":true,\"response_mode\":\"streaming\",\"note\":\"accepted, stream preview empty\"}"
                    : preview;

                return ("OK", responseStr);
            }
            catch (Exception ex) when (ex is TaskCanceledException || ex is OperationCanceledException)
            {
                return ("Timeout", $"Dify streaming submit handshake timeout after {handshakeTimeoutSeconds}s: {ex.Message}");
            }
            catch (Exception ex)
            {
                return ("Error", ex.Message);
            }
        }

        private HttpRequestMessage CreateWorkFlowRequest(DefyTestCaseWorkFlowRequest postData)
        {
            var request = new HttpRequestMessage(HttpMethod.Post, new Uri(BaseUrl))
            {
                Content = new StringContent(JsonConvert.SerializeObject(postData), Encoding.UTF8, "application/json")
            };
            request.Headers.Add("Authorization", $"Bearer {apiKey}");
            return request;
        }

        private static async Task<string> ReadStreamingPreviewAsync(HttpContent content, CancellationToken cancellationToken)
        {
            await using var stream = await content.ReadAsStreamAsync(cancellationToken).ConfigureAwait(false);
            var buffer = new byte[StreamingPreviewMaxBytes];
            var totalRead = 0;

            while (totalRead < StreamingPreviewMaxBytes)
            {
                var read = await stream.ReadAsync(buffer.AsMemory(totalRead, StreamingPreviewMaxBytes - totalRead), cancellationToken)
                    .ConfigureAwait(false);
                if (read == 0)
                {
                    break;
                }

                totalRead += read;
            }

            return totalRead > 0 ? Encoding.UTF8.GetString(buffer, 0, totalRead) : string.Empty;
        }

        public async Task<(string Status, string ResponseStr)> CallWorkFlowWithNoTimeLimit(object PostData)
        {
            var request = new HttpRequestMessage(HttpMethod.Post, new Uri(BaseUrl))
            {
                Content = new StringContent(JsonConvert.SerializeObject(PostData), Encoding.UTF8, "application/json")
            };
            request.Headers.Add("Authorization", $"Bearer {apiKey}");

            try
            {
                var response = await _sharedClient.SendAsync(request);
                var responseBody = await response.Content.ReadAsStringAsync();
                var status = response.StatusCode.ToString();
                return (status, responseBody);
            }
            catch (Exception ex)
            {
                return ("Error", ex.Message);
            }
        }

        /// <summary>
        /// P3.3-LLMTimeout: 带超时的 Dify 工作流调用。
        /// 超时后返回 ("Timeout", "...")，调用方可降级处理（如使用原始步骤描述）。
        /// 设计要点：
        ///   1. _sharedClient.Timeout = InfiniteTimeSpan，无法直接用 HttpClient.Timeout
        ///   2. 使用 CancellationTokenSource 实现超时
        ///   3. 超时后请求被取消，不占用连接池
        ///   4. 超时时间默认 60s（LLM 标准化偶发卡住场景）
        /// </summary>
        /// <param name="postData">请求体</param>
        /// <param name="timeoutSeconds">超时秒数（默认 60）</param>
        /// <returns>(Status, ResponseStr)；超时时 Status="Timeout"</returns>
        public async Task<(string Status, string ResponseStr)> CallWorkFlowWithTimeout(object PostData, int timeoutSeconds = 60)
        {
            var request = new HttpRequestMessage(HttpMethod.Post, new Uri(BaseUrl))
            {
                Content = new StringContent(JsonConvert.SerializeObject(PostData), Encoding.UTF8, "application/json")
            };
            request.Headers.Add("Authorization", $"Bearer {apiKey}");

            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(timeoutSeconds));
            try
            {
                var response = await _sharedClient.SendAsync(
                    request,
                    HttpCompletionOption.ResponseContentRead,
                    cts.Token);
                var responseBody = await response.Content.ReadAsStringAsync();
                var status = response.StatusCode.ToString();
                return (status, responseBody);
            }
            catch (OperationCanceledException) when (cts.IsCancellationRequested)
            {
                return ("Timeout", $"Dify workflow timed out after {timeoutSeconds}s");
            }
            catch (TaskCanceledException) when (cts.IsCancellationRequested)
            {
                return ("Timeout", $"Dify workflow timed out after {timeoutSeconds}s");
            }
            catch (Exception ex)
            {
                return ("Error", ex.Message);
            }
        }

        public async Task<(string Status, string ResponseStr)> DifyUploadFile(DifyUploadFileRequest difyUploadFileRequest)
        {
            try
            {
                string direPath = FileHelper.ConvertHttpToDirectory(difyUploadFileRequest.FilePath).Trim(Path.DirectorySeparatorChar);
                string filePath = Path.Combine(GlobalContext.HostingEnvironment.ContentRootPath, direPath);
                if (!File.Exists(filePath))
                {
                    return ("Error", $"未找到文件：{filePath}");
                }

                string uploadFileBaseUrl = BaseUrl?.Replace("workflows/run", "files/upload", StringComparison.CurrentCulture);
                var request = new HttpRequestMessage(HttpMethod.Post, uploadFileBaseUrl);
                request.Headers.Add("Authorization", $"Bearer {apiKey}");

                MultipartFormDataContent multipartContent = [];
                using var fileStream = File.OpenRead(filePath);
                var fileContent = new StreamContent(fileStream);
                fileContent.Headers.ContentType = new System.Net.Http.Headers.MediaTypeHeaderValue("text/plain");
                multipartContent.Add(fileContent, "file", Path.GetFileName(filePath));
                multipartContent.Add(new StringContent(difyUploadFileRequest.User), "user");
                multipartContent.Add(new StringContent("TXT"), "type");

                request.Content = multipartContent;
                var response = await _sharedClient.SendAsync(request);
                string responseBody = await response.Content.ReadAsStringAsync().ConfigureAwait(true);
                var status = response.StatusCode.ToString();
                return (status, responseBody);
            }
            catch (Exception ex)
            {
                return ("Error", ex.Message);
            }
        }
        /// <summary>
        /// PRD文件上传请求,返回文件ID
        /// </summary>
        /// <returns></returns>
        public async Task<string> DifyUploadFileReturnUploadFileId(DifyUploadFileRequest difyUploadFileRequest)
        {
            string result = null;
            (string Status, string ResponseStr) resp = await DifyUploadFile(difyUploadFileRequest);
            if (resp.Status.ToLower() == "ok" || resp.Status.ToLower() == "created")
            {
                JObject jsonObject = JObject.Parse(resp.ResponseStr);
                result = jsonObject.Value<string>("id");
            }
            return result;
        }
    }
    public class DefyTestCaseWorkFlowRequest
    {
        public string response_mode = "";
        public string user = "";
        public Dictionary<string, string> inputs = new Dictionary<string, string>();
    }
    /// <summary>
    /// PRD文件上传请求实体类
    /// </summary>
    public class DifyUploadFileRequest
    {
        /// <summary>
        /// 调用的用户名
        /// </summary>
        public string User { get; set; }
        /// <summary>
        /// 上传文件的路径
        /// </summary>
        public string FilePath { get; set; }
    }

    public static class DifyWorkflowInputKeys
    {
        public const string RunGuid = "runGuid";
        public const string Module = "module";
        public const string TestCase = "testCase";
        public const string UserCredentials = "userCredentials";
        public const string IsMonitor = "isMonitor";
        public const string TestStepComplete = "testStepComplete";
        public const string EnvironmentId = "environmentId";
        public const string TestCaseId = "testCaseId";
        public const string ScreenName = "screenName";
        public const string ProjectId = "projectId";
        public const string PreviousFailureSummary = "previousFailureSummary";
        public const string PreviousFailurePhase = "previousFailurePhase";
        public const string PreviousFailureDetails = "previousFailureDetails";
        public const string PreviousFailedSteps = "previousFailedSteps";

        public static readonly string[] AllKeys = new[]
        {
            RunGuid, Module, TestCase, UserCredentials, IsMonitor,
            TestStepComplete, EnvironmentId, TestCaseId, ScreenName,
            ProjectId, PreviousFailureSummary,
            PreviousFailurePhase, PreviousFailureDetails, PreviousFailedSteps
        };
    }
}
