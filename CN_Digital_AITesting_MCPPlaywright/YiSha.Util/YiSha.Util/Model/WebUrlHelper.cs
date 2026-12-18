using System;
using System.Collections.Generic;
using System.Linq;

namespace YiSha.Util.Model
{
    public static class WebUrlHelper
    {
        public static string GetBaseUrl(string webUiBaseUrl)
        {
            if (string.IsNullOrWhiteSpace(webUiBaseUrl))
                return null;
            
            return webUiBaseUrl.TrimEnd('/');
        }

        public static string GenerateBatchRunUrl(string webUiBaseUrl, long projectId, long batchRunId)
        {
            var baseUrl = GetBaseUrl(webUiBaseUrl);
            if (string.IsNullOrEmpty(baseUrl))
                return null;

            return $"{baseUrl}/site/{projectId}/batch/{batchRunId}";
        }

        public static string GenerateTestCaseRunUrl(string webUiBaseUrl, long projectId, long testCaseId, long runHistoryId)
        {
            var baseUrl = GetBaseUrl(webUiBaseUrl);
            if (string.IsNullOrEmpty(baseUrl))
                return null;

            return $"{baseUrl}/site/{projectId}/testCase/{testCaseId}/run/{runHistoryId}";
        }

        public static string GenerateTestCaseListUrl(string webUiBaseUrl, long projectId)
        {
            var baseUrl = GetBaseUrl(webUiBaseUrl);
            if (string.IsNullOrEmpty(baseUrl))
                return null;

            return $"{baseUrl}/site/{projectId}/testCase";
        }

        public static string GenerateTestCaseDetailUrl(string webUiBaseUrl, long testCaseId, long suiteId = 0, string token = null)
        {
            var baseUrl = GetBaseUrl(webUiBaseUrl);
            if (string.IsNullOrEmpty(baseUrl))
                return null;

            var url = $"{baseUrl}/suite/Detail/{testCaseId}";
            
            var queryParams = new List<string>();
            if (suiteId > 0)
            {
                queryParams.Add($"suiteId={suiteId}");
            }
            if (!string.IsNullOrEmpty(token))
            {
                queryParams.Add($"token={token}");
            }
            
            if (queryParams.Any())
            {
                url += "?" + string.Join("&", queryParams);
            }
            
            return url;
        }
    }
}
