using System;
using System.Collections.Generic;
using System.IO;
using Newtonsoft.Json.Linq;
using YiSha.Model.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// Recording screenshot storage — saves per-step screenshots to the file system and
    /// resolves their public URL. Used by RecordingController.stop (request-body screenshots)
    /// and OrchestratorStepExecutor (MCP stop_recording response screenshots).
    ///
    /// Storage layout (aligned with execution screenshots — FileHelper UploadFileType.ScreenShot):
    ///   {ContentRootPath}/Resource/ScreenShot/{runGuid}_step_{N}.png
    /// Public URL: /Resource/ScreenShot/{runGuid}_step_{N}.png
    /// (same directory + URL prefix as execution screenshots so the frontend loads them
    ///  the same way via ${VITE_API_BASE_URL}${url}).
    ///
    /// Failure policy: screenshot save failures are logged but NEVER thrown — the recording
    /// stop flow must not be blocked by a screenshot write error (spec §4 Requirement).
    /// </summary>
    public static class RecordingScreenshotStorage
    {
        private const string RelativeDir = "Resource";
        private const string RecordingSubDir = "ScreenShot";

        /// <summary>
        /// Resolve the base root path. Prefers GlobalContext.HostingEnvironment.ContentRootPath;
        /// falls back to AppContext.BaseDirectory when HostingEnvironment is not yet initialized
        /// (e.g. unit tests that do not set GlobalContext).
        /// </summary>
        public static string ResolveBaseRootPath(string overrideBaseRootPath = null)
        {
            if (!string.IsNullOrEmpty(overrideBaseRootPath))
            {
                return overrideBaseRootPath;
            }

            var contentRoot = GlobalContext.HostingEnvironment?.ContentRootPath;
            return !string.IsNullOrEmpty(contentRoot) ? contentRoot : AppContext.BaseDirectory;
        }

        /// <summary>
        /// Absolute directory holding all screenshots (same as execution screenshots).
        /// No per-runGuid subdirectory — files are namespaced by filename prefix
        /// ({runGuid}_step_{N}.png) to stay in the same flat directory as
        /// execution screenshots (jietu_*.jpg), so the frontend loads them via
        /// the same static-file URL prefix.
        /// </summary>
        public static string GetScreenshotDirectory(string runGuid = null, string baseRootPath = null)
        {
            var root = ResolveBaseRootPath(baseRootPath);
            return Path.Combine(root, RelativeDir, RecordingSubDir);
        }

        /// <summary>
        /// Absolute directory holding all recording screenshots
        /// (i.e. {baseRoot}/Resource/ScreenShot). Used by the cleanup job to enumerate
        /// recording screenshot files (prefixed with runGuid_step_). Returns a path
        /// whether or not the directory exists.
        /// </summary>
        public static string GetRecordingRootDirectory(string baseRootPath = null)
        {
            var root = ResolveBaseRootPath(baseRootPath);
            return Path.Combine(root, RelativeDir, RecordingSubDir);
        }

        /// <summary>
        /// Absolute file path for a single step screenshot.
        /// File name: {runGuid}_step_{N}.png (namespaced by runGuid to avoid clashes
        /// with execution screenshots jietu_*.jpg in the same directory).
        /// </summary>
        public static string GetScreenshotFilePath(string runGuid, int stepNo, string baseRootPath = null)
        {
            return Path.Combine(GetScreenshotDirectory(runGuid, baseRootPath), $"{runGuid}_step_{stepNo}.png");
        }

        /// <summary>
        /// Public URL for a step screenshot. Uses the same /Resource/ScreenShot/ prefix
        /// as execution screenshots so the frontend loads both via
        /// ${VITE_API_BASE_URL}${url} without special-casing.
        /// </summary>
        public static string GetScreenshotUrl(string runGuid, int stepNo)
        {
            return $"/Resource/ScreenShot/{runGuid}_step_{stepNo}.png";
        }

        /// <summary>
        /// Save a single screenshot from raw bytes. Returns true when the file was written.
        /// Empty/null bytes are skipped (no file, no exception).
        /// Directory creation is idempotent (safe to call repeatedly for the same runGuid).
        /// </summary>
        public static bool SaveScreenshotBytes(string runGuid, int stepNo, byte[] bytes, string baseRootPath = null)
        {
            if (string.IsNullOrEmpty(runGuid) || bytes == null || bytes.Length == 0)
            {
                return false;
            }

            try
            {
                var dir = GetScreenshotDirectory(runGuid, baseRootPath);
                Directory.CreateDirectory(dir);
                // File name must match GetScreenshotFilePath / GetScreenshotUrl:
                // {runGuid}_step_{N}.png (namespaced by runGuid to avoid overwrites
                // across runs and to match the public URL served by static files).
                var filePath = Path.Combine(dir, $"{runGuid}_step_{stepNo}.png");
                File.WriteAllBytes(filePath, bytes);
                return true;
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[RecordingScreenshotStorage] Failed to save screenshot runGuid={runGuid}, " +
                    $"stepNo={stepNo}: {ex.Message}");
                return false;
            }
        }

        /// <summary>
        /// Read a screenshot file. Returns (exists, bytes). When the file is missing,
        /// exists=false and bytes is empty — the caller maps this to a 404 response.
        /// </summary>
        public static (bool Exists, byte[] Bytes) TryReadScreenshot(string runGuid, int stepNo, string baseRootPath = null)
        {
            var filePath = GetScreenshotFilePath(runGuid, stepNo, baseRootPath);
            if (!File.Exists(filePath))
            {
                return (false, Array.Empty<byte>());
            }

            try
            {
                return (true, File.ReadAllBytes(filePath));
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[RecordingScreenshotStorage] Failed to read screenshot runGuid={runGuid}, " +
                    $"stepNo={stepNo}: {ex.Message}");
                return (false, Array.Empty<byte>());
            }
        }

        /// <summary>
        /// Parse the screenshots array from an MCP stop_recording JSON-RPC response and
        /// save each screenshot, binding the resulting URL onto the matching RecordedStepItem.
        ///
        /// Accepts either the raw MCP JSON-RPC envelope
        ///   { "result":{ "content":[{"type":"text","text":"{...}"}] } }
        /// or the already-unwrapped tool payload
        ///   { "status":"success", "actions":[...], "screenshots":[{"step_no":1,"screenshot_bytes":"<base64>"}] }
        /// so callers do not need to know the wrapping depth.
        /// </summary>
        public static void SaveScreenshotsFromMcpResponse(
            string runGuid, JObject mcpResponse, List<RecordedStepItem> steps, string baseRootPath = null)
        {
            if (string.IsNullOrEmpty(runGuid) || mcpResponse == null || steps == null || steps.Count == 0)
            {
                return;
            }

            try
            {
                var screenshots = ResolveScreenshotsArray(mcpResponse);
                if (screenshots == null || screenshots.Count == 0)
                {
                    return;
                }

                foreach (var shot in screenshots)
                {
                    var stepNo = shot["step_no"]?.Value<int>() ?? 0;
                    if (stepNo <= 0)
                    {
                        continue;
                    }

                    var bytes = DecodeScreenshotBytes(shot["screenshot_bytes"]);
                    if (SaveScreenshotBytes(runGuid, stepNo, bytes, baseRootPath))
                    {
                        var matchingStep = steps.Find(s => s.StepNo == stepNo);
                        if (matchingStep != null)
                        {
                            matchingStep.ScreenshotUrl = GetScreenshotUrl(runGuid, stepNo);
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[RecordingScreenshotStorage] SaveScreenshotsFromMcpResponse failed runGuid={runGuid}: {ex.Message}");
            }
        }

        /// <summary>
        /// Find the "screenshots" JArray in either the top-level payload or the MCP
        /// result.content[0].text JSON envelope.
        /// </summary>
        private static JArray ResolveScreenshotsArray(JObject mcpResponse)
        {
            var direct = mcpResponse["screenshots"] as JArray;
            if (direct != null && direct.Count > 0)
            {
                return direct;
            }

            try
            {
                var content = mcpResponse["result"]?["content"] as JArray;
                if (content != null && content.Count > 0)
                {
                    var text = content[0]?["text"]?.ToString();
                    if (!string.IsNullOrEmpty(text) && text.TrimStart().StartsWith("{"))
                    {
                        var parsed = JObject.Parse(text);
                        return parsed["screenshots"] as JArray;
                    }
                }
            }
            catch
            {
                /* content unwrap failed — no screenshots available */
            }

            return null;
        }

        /// <summary>
        /// Save screenshots carried in the RecordingStopRequest body and bind URLs onto steps.
        /// Each payload carries step_no + base64-encoded PNG bytes (JSON cannot transport raw bytes).
        /// </summary>
        public static void SaveScreenshotsFromRequest(
            string runGuid, List<RecordingScreenshotPayload> screenshots,
            List<RecordedStepItem> steps, string baseRootPath = null)
        {
            if (string.IsNullOrEmpty(runGuid) || screenshots == null || screenshots.Count == 0
                || steps == null || steps.Count == 0)
            {
                return;
            }

            try
            {
                foreach (var shot in screenshots)
                {
                    if (shot == null || shot.StepNo <= 0)
                    {
                        continue;
                    }

                    var bytes = DecodeScreenshotBytes(shot.ScreenshotBytesBase64);
                    if (SaveScreenshotBytes(runGuid, shot.StepNo, bytes, baseRootPath))
                    {
                        var matchingStep = steps.Find(s => s.StepNo == shot.StepNo);
                        if (matchingStep != null)
                        {
                            matchingStep.ScreenshotUrl = GetScreenshotUrl(runGuid, shot.StepNo);
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[RecordingScreenshotStorage] SaveScreenshotsFromRequest failed runGuid={runGuid}: {ex.Message}");
            }
        }

        private static byte[] DecodeScreenshotBytes(JToken token)
        {
            if (token == null)
            {
                return Array.Empty<byte>();
            }

            try
            {
                switch (token.Type)
                {
                    case JTokenType.String:
                        return Convert.FromBase64String(token.Value<string>() ?? "");
                    case JTokenType.Bytes:
                        return token.Value<byte[]>() ?? Array.Empty<byte>();
                    case JTokenType.Null:
                        return Array.Empty<byte>();
                    default:
                        return Convert.FromBase64String(token.ToString());
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[RecordingScreenshotStorage] Failed to decode screenshot bytes: {ex.Message}");
                return Array.Empty<byte>();
            }
        }

        private static byte[] DecodeScreenshotBytes(string base64)
        {
            if (string.IsNullOrEmpty(base64))
            {
                return Array.Empty<byte>();
            }

            try
            {
                return Convert.FromBase64String(base64);
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[RecordingScreenshotStorage] Failed to decode base64 screenshot bytes: {ex.Message}");
                return Array.Empty<byte>();
            }
        }
    }

    /// <summary>
    /// Screenshot payload carried in RecordingStopRequest.Screenshots.
    /// ScreenshotBytesBase64 holds the PNG bytes as a base64 string (JSON cannot carry raw bytes).
    /// </summary>
    public class RecordingScreenshotPayload
    {
        public int StepNo { get; set; }

        /// <summary>Base64-encoded PNG bytes for this step's screenshot.</summary>
        public string ScreenshotBytesBase64 { get; set; } = "";
    }
}
